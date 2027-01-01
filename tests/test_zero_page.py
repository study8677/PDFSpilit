"""Regression tests for zero-page, single-page, and multi-page PDF handling."""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

APP_PATH = Path(__file__).resolve().parent.parent / "pdfSplit" / "app.py"


def _load_app_module():
    """Load pdfSplit/app.py with lightweight stubs when Flask/PyPDF2 are absent."""
    injected = {}
    if importlib.util.find_spec("flask") is None:
        flask = types.ModuleType("flask")

        class FakeFlask:
            def __init__(self, _name):
                self.config = {}
                self.secret_key = None

            def route(self, *_a, **_k):
                return lambda fn: fn

        flask.Flask = FakeFlask
        flask.render_template = lambda tpl, **ctx: ("template", tpl, ctx)
        flask.request = types.SimpleNamespace(form={}, files={}, url="/")
        flask.send_file = lambda buf, **kw: ("file", buf.getvalue(), kw)
        flask.redirect = lambda url: ("redirect", url)
        flask.url_for = lambda endpoint, **kw: f"/{endpoint}"
        flask.flash = lambda msg: None
        injected["flask"] = flask

    if importlib.util.find_spec("werkzeug") is None:
        wz = types.ModuleType("werkzeug")
        wu = types.ModuleType("werkzeug.utils")
        wu.secure_filename = lambda name: name
        injected["werkzeug"] = wz
        injected["werkzeug.utils"] = wu

    if importlib.util.find_spec("PyPDF2") is None:
        pypdf2 = types.ModuleType("PyPDF2")
        pypdf2.PdfReader = object
        pypdf2.PdfWriter = object
        injected["PyPDF2"] = pypdf2

    with mock.patch.dict(sys.modules, injected), mock.patch("os.makedirs"):
        spec = importlib.util.spec_from_file_location("pdfsplit_app_under_test", APP_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


class ZeroPagePdfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.uploads = Path(self.tmp.name) / "uploads"
        self.outputs = Path(self.tmp.name) / "outputs"
        self.uploads.mkdir()
        self.outputs.mkdir()
        self.mod = _load_app_module()
        self.mod.app.config["UPLOAD_FOLDER"] = str(self.uploads)
        self.mod.app.config["OUTPUT_FOLDER"] = str(self.outputs)

    def _fake_reader(self, pages):
        class Reader:
            def __init__(self, _fh):
                self.pages = list(pages)
        return Reader

    def _fake_writer_cls(self):
        class Writer:
            def __init__(self):
                self.pages = []

            def add_page(self, page):
                self.pages.append(page)

            def write(self, fh):
                fh.write(b",".join(p.encode("utf-8") for p in self.pages))
        return Writer

    def test_split_options_and_split_pdf_reject_zero_page_pdf(self) -> None:
        (self.uploads / "empty.pdf").write_bytes(b"%PDF-1.4")
        flashed = []
        with (
            mock.patch.object(self.mod.PyPDF2, "PdfReader", self._fake_reader([])),
            mock.patch.object(self.mod, "flash", side_effect=flashed.append),
            mock.patch.object(self.mod, "redirect", side_effect=lambda u: ("redirect", u)),
            mock.patch.object(self.mod, "url_for", side_effect=lambda ep, **kw: f"/{ep}"),
            mock.patch.object(self.mod, "request", types.SimpleNamespace(form={"filename": "empty.pdf", "split_type": "single"})),
        ):
            opt_res = self.mod.split_options("empty.pdf")
            split_res = self.mod.split_pdf()

        self.assertEqual(opt_res, ("redirect", "/index"))
        self.assertEqual(split_res, ("redirect", "/index"))
        self.assertEqual(flashed, ["该PDF文件没有页面，请重新上传有效的PDF文件!"] * 2)
        self.assertEqual(list(self.outputs.iterdir()), [])
        self.assertTrue((self.uploads / "empty.pdf").exists())

    def test_split_pdf_handles_one_and_multiple_pages(self) -> None:
        for pages, expected_names in ((["p1"], ["page_1.pdf"]), (["p1", "p2", "p3"], ["page_1.pdf", "page_2.pdf", "page_3.pdf"])):
            with self.subTest(count=len(pages)):
                name = f"doc_{len(pages)}.pdf"
                (self.uploads / name).write_bytes(b"%PDF-1.4")
                with (
                    mock.patch.object(self.mod.PyPDF2, "PdfReader", self._fake_reader(pages)),
                    mock.patch.object(self.mod.PyPDF2, "PdfWriter", self._fake_writer_cls()),
                    mock.patch.object(self.mod, "send_file", side_effect=lambda buf, **kw: buf.getvalue()),
                    mock.patch.object(self.mod, "request", types.SimpleNamespace(form={"filename": name, "split_type": "single"})),
                ):
                    data = self.mod.split_pdf()
                with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                    self.assertEqual(sorted(zf.namelist()), expected_names)


if __name__ == "__main__":
    unittest.main()
