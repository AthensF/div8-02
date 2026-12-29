"""Land a local PDF and simulate a pdf_arrived event."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

if __package__:
    from .arrival import DAG_ID, INBOX, ROOT, require_pdf
else:
    from arrival import DAG_ID, INBOX, ROOT, require_pdf


def submit(pdf, inbox=INBOX):
    require_pdf(pdf)
    event_id = uuid4().hex
    destination = inbox / event_id / pdf.name
    destination.parent.mkdir(parents=True)
    partial = destination.with_name(destination.name + ".partial")
    shutil.copyfile(pdf, partial)
    partial.rename(destination)
    event = {"type": "pdf_arrived", "event_id": event_id,
             "pdf_path": destination.relative_to(inbox).as_posix()}
    run_id = f"pdf_arrived__{event_id}"
    subprocess.run(
        ["astro", "dev", "run", "dags", "trigger", DAG_ID,
         "--run-id", run_id, "--conf", json.dumps(event)],
        cwd=ROOT / "airflow",
        check=True,
    )
    return run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    try:
        run_id = submit(args.pdf)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Arrival not submitted: {error}\n")
    print(f"Submitted {run_id}")


if __name__ == "__main__":
    main()
