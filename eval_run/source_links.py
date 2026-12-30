"""Locate values by JSON Pointer in the original evaluation inputs."""

import hashlib
import json
import re
from bisect import bisect_right
from dataclasses import dataclass
from os.path import relpath
from pathlib import Path
from urllib.parse import quote

from .inputs import pointer

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s{}\[\],:"]+')
LINE_BREAK = re.compile(r"\r\n|\r|\n")


def _line_index(text):
    """Index the token positions of an already validated JSON document."""
    line_breaks = [match.start() for match in LINE_BREAK.finditer(text)]
    tokens = iter(TOKEN.finditer(text))
    result = {}

    def visit(token, location):
        result[pointer(location)] = bisect_right(line_breaks, token.start()) + 1
        if token[0] == "{":
            for key in tokens:
                if key[0] == "}":
                    break
                if key[0] != ",":
                    next(tokens)  # Colon before the property value.
                    visit(next(tokens), (*location, json.loads(key[0])))
        elif token[0] == "[":
            index = 0
            for item in tokens:
                if item[0] == "]":
                    break
                if item[0] != ",":
                    visit(item, (*location, index))
                    index += 1

    visit(next(tokens), ())
    return result


@dataclass(frozen=True)
class SourceLinks:
    target: str
    lines: dict[str, int]

    @classmethod
    def from_summary(cls, summary, report_directory):
        path = Path(summary["path"]).resolve()
        target = quote(Path(relpath(path, start=Path(report_directory).resolve())).as_posix())
        if summary["json_valid"]:
            try:
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() == summary["sha256"]:
                    return cls(target, _line_index(data.decode("utf-8-sig")))
            except (OSError, UnicodeError):
                pass
        return cls(target, {})

    def file_link(self, label):
        return f"[{label}]({self.target})"

    def field_link(self, entity_path, field):
        if entity_path is None:
            return None
        if field == "parent_hardware_set_ref":
            field_path = entity_path.rsplit("/", 2)[0] + "/hardware_set_ref"
        else:
            field_path = entity_path + "/" + field.replace(".", "/")

        location = field_path
        while location and location not in self.lines:
            location = location.rpartition("/")[0]
        line = self.lines.get(location)
        if line is None:
            return self.file_link("Open JSON")
        label = f"Line {line}" if location == field_path else f"Near line {line}"
        return f"[{label}]({self.target}#L{line})"
