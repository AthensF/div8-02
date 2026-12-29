import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .arrival import validate_event
from .pdf_to_markdown import MARKDOWN, PAGES, artifacts
from .trigger_pdf_arrival import submit


class ArtifactsTest(unittest.TestCase):
    def test_text_parity_and_deterministic_page_ids(self):
        text = ["# Opening 001\n\n| café | Size |\n", "Next page\n* Hinges\n"]
        args = ("Reference.pdf", "abc", "2.3", 2,
                [{"metadata": {"page_number": i}, "text": page} for i, page in enumerate(text, 1)])
        conversion, files = artifacts(*args)
        self.assertEqual(artifacts(*args), (conversion, files))
        records = [json.loads(line) for line in files[PAGES].decode().splitlines()]
        self.assertEqual([row["markdown"] for row in records], text)
        self.assertEqual([row["pdf_page_number"] for row in records], [1, 2])
        self.assertEqual([row["page_id"] for row in records], [f"{conversion}:1", f"{conversion}:2"])
        self.assertEqual(files[MARKDOWN].decode(), "".join(
            f"<!-- PDF page {i} -->\n\n{page}\n\n" for i, page in enumerate(text, 1)
        ))

    def test_missing_or_out_of_order_pages_fail(self):
        for numbers in ([1], [2, 1], [1, 1]):
            with self.subTest(numbers=numbers), self.assertRaises(ValueError):
                artifacts("reference.pdf", "abc", "2.3", 2,
                          [{"metadata": {"page_number": i}, "text": ""} for i in numbers])


class ArrivalTest(unittest.TestCase):
    def test_complete_copy_exists_before_event_submission(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pdf = root / "Bridgeport REF.pdf"
            pdf.write_bytes(b"%PDF-1.7\nfixture")
            inbox = root / "inbox"

            def check_call(argv, **kwargs):
                event = json.loads(argv[argv.index("--conf") + 1])
                event_id, destination = validate_event(event, inbox)
                self.assertEqual(destination.name, pdf.name)
                self.assertEqual(destination.read_bytes(), pdf.read_bytes())
                self.assertIn(f"pdf_arrived__{event_id}", argv)
                self.assertTrue(kwargs["check"])

            with patch("ingestion.trigger_pdf_arrival.subprocess.run", side_effect=check_call) as run:
                self.assertNotEqual(submit(pdf, inbox), submit(pdf, inbox))
                self.assertEqual(run.call_count, 2)

    def test_bad_file_does_not_queue_event(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            not_pdf = root / "invalid.pdf"
            not_pdf.write_text("Not a PDF")
            with patch("ingestion.trigger_pdf_arrival.subprocess.run") as run:
                with self.assertRaises(ValueError):
                    submit(not_pdf, root / "inbox")
                run.assert_not_called()

    def test_event_cannot_escape_its_inbox(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inbox = root / "inbox"
            event_id = "a" * 32
            (inbox / event_id).mkdir(parents=True)
            outside = root / "outside.pdf"
            outside.write_bytes(b"%PDF-1.7")
            (inbox / event_id / "link.pdf").symlink_to(outside)
            for path in (str(outside), f"{event_id}/../outside.pdf", f"{event_id}/link.pdf"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    validate_event({"type": "pdf_arrived", "event_id": event_id, "pdf_path": path}, inbox)
