import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

import PyPDF2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pdfSplit"))
import app as pdf_app


def _make_pdf_bytes(num_pages: int) -> bytes:
    writer = PyPDF2.PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=72, height=72)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class UploadEmptyFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.upload_dir = os.path.join(self.tmp.name, "uploads")
        self.output_dir = os.path.join(self.tmp.name, "outputs")
        os.makedirs(self.upload_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)
        pdf_app.app.config["TESTING"] = True
        pdf_app.app.config["UPLOAD_FOLDER"] = self.upload_dir
        pdf_app.app.config["OUTPUT_FOLDER"] = self.output_dir
        self.client = pdf_app.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_pdf_shows_chinese_message_and_returns_to_upload_form(self):
        resp = self.client.post(
            "/upload",
            data={"pdf_file": (io.BytesIO(b""), "empty.pdf")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("为空", body)
        self.assertFalse(os.path.exists(os.path.join(self.upload_dir, "empty.pdf")))
        self.assertEqual(os.listdir(self.output_dir), [])

    def test_nonempty_one_page_and_multi_page_pdfs_succeed(self):
        for name, pages in (("one.pdf", 1), ("two.pdf", 2)):
            resp = self.client.post(
                "/upload",
                data={"pdf_file": (io.BytesIO(_make_pdf_bytes(pages)), name)},
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            self.assertEqual(resp.status_code, 200)
            body = resp.get_data(as_text=True)
            self.assertIn(name, body)
            self.assertTrue(os.path.exists(os.path.join(self.upload_dir, name)))


if __name__ == "__main__":
    unittest.main()
