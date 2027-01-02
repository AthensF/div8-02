"""Subscription-only Codex adapter; no API-key or alternate-provider fallback."""

import json
import os
import re
import selectors
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Protocol

from .context import ExtractionError

PROVIDER_NAME = "codex_cli"
DEFAULT_MODEL = "gpt-6.2-sol"
REASONING_EFFORT = "low"
DEFAULT_TIMEOUT = 2400
DISABLED_FEATURES = (
    "shell_tool", "shell_snapshot", "view_image", "apps", "hooks", "plugins",
    "remote_plugin", "memories", "goals", "fast_mode", "ultrafast_mode",
    "request_permissions_tool", "tool_suggest",
)
USAGE_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    prompt: bytes
    schema: bytes
    activity: Callable[[dict], None] | None = None


@dataclass(frozen=True)
class ProviderResult:
    final_json: bytes
    usage: dict[str, int] | None = None
    cost_usd: float | None = None


class Provider(Protocol):
    def extract(self, request: ProviderRequest) -> ProviderResult: ...


class ProviderFailure(ExtractionError):
    def __init__(self, code, usage=None):
        super().__init__(code)
        self.usage = usage


def model_from_environment():
    if os.getenv("SEMANTIC_PROVIDER", PROVIDER_NAME) != PROVIDER_NAME:
        raise ExtractionError("unsupported_semantic_provider")
    model = os.getenv("SEMANTIC_MODEL", DEFAULT_MODEL)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,127}", model):
        raise ExtractionError("invalid_model_id")
    return model


def timeout_from_environment():
    try:
        timeout = int(os.getenv("SEMANTIC_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT)))
    except ValueError:
        raise ExtractionError("invalid_provider_timeout") from None
    if not 1 <= timeout <= 3600:
        raise ExtractionError("invalid_provider_timeout")
    return timeout


def _failure_code(text):
    text = text.lower()
    if any(value in text for value in ("usage limit", "rate limit", "rate_limit", "insufficient_quota")):
        return "codex_usage_limit"
    if any(value in text for value in ("invalid schema", "invalid_json_schema", "schema validation")):
        return "codex_schema_rejected"
    if any(value in text for value in ("not supported when using codex", "model is not supported", "model_not_found")):
        return "codex_model_unavailable"
    if "unauthorized" in text or "authentication" in text or "refresh token" in text:
        return "codex_auth_failed"
    if "fs sandbox helper failed" in text or "sandbox-exec:" in text:
        return "codex_sandbox_initialization_failed"
    if "error creating thread" in text or "error loading config" in text:
        return "codex_configuration_failed"
    if any(value in text for value in ("max_output_tokens", "truncated", "token limit", "context window", "incomplete")):
        return "codex_output_incomplete"
    return "codex_turn_failed"


def _event_activity(line):
    try:
        event = json.loads(line)
        kind = event.get("type")
    except (AttributeError, TypeError, ValueError):
        return None
    if not isinstance(kind, str) or kind not in {
        "thread.started", "turn.started", "item.started", "item.updated", "item.completed",
        "turn.completed", "turn.failed", "error",
    }:
        return None
    activity = {"event": kind}
    if kind in {"item.started", "item.updated", "item.completed"}:
        item = event.get("item")
        item_type = item.get("type") if isinstance(item, dict) else None
        activity["itemType"] = item_type if item_type in ("agent_message", "reasoning") else "other"
    if kind == "turn.completed":
        usage = event.get("usage")
        if isinstance(usage, dict):
            usage = {
                key: value for key, value in usage.items()
                if key in USAGE_FIELDS and type(value) is int and value >= 0
            }
            if usage:
                activity["usage"] = usage
    return activity


def _completed_usage(stdout, stderr, returncode):
    completed = []
    errors = []
    unexpected_tool = False
    try:
        for line in stdout.splitlines():
            event = json.loads(line)
            kind = event.get("type")
            if kind == "turn.completed":
                completed.append(event.get("usage"))
            elif kind in {"turn.failed", "error"}:
                errors.append(json.dumps(event))
            elif kind in {"item.started", "item.updated", "item.completed"}:
                item = event["item"]
                if item["type"] == "error":
                    errors.append(json.dumps(item))
                elif item["type"] not in {"agent_message", "reasoning"}:
                    unexpected_tool = True
    except (AttributeError, KeyError, TypeError, ValueError):
        if returncode:
            raise ProviderFailure(_failure_code(stderr.decode("utf-8", errors="replace"))) from None
        raise ProviderFailure("invalid_codex_event_stream") from None

    usage = None
    if len(completed) == 1 and isinstance(completed[0], dict):
        usage = {
            key: value for key, value in completed[0].items()
            if key in USAGE_FIELDS and type(value) is int and value >= 0
        } or None
    if unexpected_tool:
        raise ProviderFailure("unexpected_codex_tool_activity", usage)
    if returncode or errors:
        raise ProviderFailure(_failure_code("\n".join([*errors, stderr.decode("utf-8", errors="replace")])), usage)
    if len(completed) != 1:
        raise ProviderFailure("codex_turn_not_completed", usage)
    return usage


class CodexProvider:
    def __init__(self, timeout):
        binary = shutil.which(os.getenv("SEMANTIC_CODEX_EXECUTABLE", "codex"))
        if binary is None:
            raise ProviderFailure("codex_executable_not_found")
        self.binary = str(Path(binary).resolve())
        self.timeout = timeout

    def _environment(self):
        # Do not pass on the Airflow, API, or Snowflake credentials.
        env = {"HOME": str(Path.home()), "PATH": f"{Path(self.binary).parent}:/usr/bin:/bin:/usr/sbin:/sbin"}
        if os.getenv("CODEX_HOME"):
            env["CODEX_HOME"] = str(Path(os.environ["CODEX_HOME"]).expanduser().resolve())
        return env

    def _run_streaming(self, args, working_dir, *, timeout, input, observe):
        command = [self.binary, *args]
        stdout, stderr = bytearray(), bytearray()
        line_start = 0
        pending = memoryview(input or b"")

        def publish(line):
            try:
                observe(line)
            except Exception:
                # Observability must not change the extraction outcome.
                pass

        with subprocess.Popen(
            command, cwd=working_dir, env=self._environment(),
            stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        ) as process:
            deadline = time.monotonic() + timeout
            try:
                # Drain both output pipes while sending stdin. The same deadline
                # covers a silent process and any pipe still open after it exits.
                with selectors.DefaultSelector() as streams:
                    for stream, event, buffer in (
                        (process.stdout, selectors.EVENT_READ, stdout),
                        (process.stderr, selectors.EVENT_READ, stderr),
                        (process.stdin, selectors.EVENT_WRITE, None),
                    ):
                        if stream is not None:
                            os.set_blocking(stream.fileno(), False)
                            streams.register(stream, event, buffer)
                    while streams.get_map():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, timeout)
                        for key, event in streams.select(remaining):
                            try:
                                if event == selectors.EVENT_WRITE:
                                    try:
                                        if pending:
                                            pending = pending[os.write(key.fd, pending[:65536]):]
                                    except BrokenPipeError:
                                        pending = pending[len(pending):]
                                    if pending:
                                        continue
                                else:
                                    chunk = os.read(key.fd, 65536)
                                    buffer = key.data
                                    if chunk:
                                        position = len(buffer)
                                        buffer.extend(chunk)
                                        if buffer is stdout:
                                            while (end := stdout.find(b"\n", position)) != -1:
                                                publish(stdout[line_start:end])
                                                line_start = position = end + 1
                                        continue
                                    if buffer is stdout and line_start < len(stdout):
                                        publish(stdout[line_start:])
                            except BlockingIOError:
                                continue
                            streams.unregister(key.fileobj)
                            key.fileobj.close()
                process.wait(timeout=max(0, deadline - time.monotonic()))
            finally:
                # Stay in Airflow's process group so its cancellation still reaches Codex.
                if process.poll() is None:
                    process.kill()
        return subprocess.CompletedProcess(command, process.returncode, bytes(stdout), bytes(stderr))

    def _run(self, args, working_dir, *, timeout, input=None, observe=None):
        try:
            if observe is not None:
                return self._run_streaming(args, working_dir, timeout=timeout, input=input, observe=observe)
            return subprocess.run(
                [self.binary, *args], input=input, cwd=working_dir, env=self._environment(),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False,
                stdin=subprocess.DEVNULL if input is None else None,
            )
        except subprocess.TimeoutExpired:
            raise ProviderFailure("codex_timeout") from None
        except OSError:
            raise ProviderFailure("codex_launch_failed") from None

    def settings(self):
        with TemporaryDirectory(prefix="schedule-codex-") as directory:
            result = self._run(["--version"], directory, timeout=15)
        version = result.stdout.decode("utf-8", errors="replace").strip()
        if result.returncode or not re.fullmatch(r"codex-cli [0-9][a-zA-Z0-9.+-]*", version):
            raise ProviderFailure("codex_version_not_detected")
        return {
            "auth_mode": "chatgpt",
            "cli_version": version.removeprefix("codex-cli "),
            "reasoning_effort": REASONING_EFFORT,
            "timeout_seconds": self.timeout,
        }

    def extract(self, request):
        with TemporaryDirectory(prefix="schedule-codex-") as directory:
            scratch = Path(directory).resolve()
            auth = self._run(
                ["-c", 'forced_login_method="chatgpt"', "login", "status"], scratch, timeout=20,
            )
            if auth.returncode or b"Logged in using ChatGPT" not in auth.stdout + auth.stderr:
                raise ProviderFailure("codex_chatgpt_sign_in_required")

            schema = scratch / "schema.json"
            answer = scratch / "response.json"
            schema.write_bytes(request.schema)
            # The sandboxed Codex filesystem helper needs its binary and the scratch directory.
            filesystem = f'{{":minimal"="read",{json.dumps(self.binary)}="read",{json.dumps(str(scratch))}="read"}}'
            args = [
                "--ask-for-approval", "never", "exec", "--strict-config",
                "--ignore-user-config", "--ignore-rules", "--ephemeral",
                "--skip-git-repo-check", "--no-subagents", "--color", "never",
                "--model", request.model,
                "-c", 'model_provider="openai"',
                "-c", 'forced_login_method="chatgpt"',
                "-c", f'model_reasoning_effort="{REASONING_EFFORT}"',
                "-c", 'web_search="disabled"',
                "-c", 'mcp_servers={}',
                "-c", 'allow_login_shell=false',
                "-c", 'skills.bundled.enabled=false',
                "-c", 'skills.include_instructions=false',
                "-c", 'default_permissions="schedule_extract"',
                "-c", f"permissions.schedule_extract.filesystem={filesystem}",
                "-c", 'permissions.schedule_extract.network.enabled=false',
            ]
            for feature in DISABLED_FEATURES:
                args.extend(("--disable", feature))
            args.extend(("--json", "--output-schema", str(schema), "--output-last-message", str(answer), "-"))
            observe = None
            if request.activity is not None:
                last_update = float("-inf")

                def observe(line):
                    nonlocal last_update
                    activity = _event_activity(line)
                    if activity is None:
                        return
                    if activity["event"] == "item.updated":
                        now = time.monotonic()
                        if now - last_update < 1:
                            return
                        last_update = now
                    request.activity(activity)
            result = self._run(args, scratch, timeout=self.timeout, input=request.prompt, observe=observe)
            usage = _completed_usage(result.stdout, result.stderr, result.returncode)
            if not answer.is_file() or answer.stat().st_size == 0:
                raise ProviderFailure("codex_no_final_response", usage)
            return ProviderResult(answer.read_bytes(), usage=usage)
