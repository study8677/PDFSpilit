import tomllib
from io import BytesIO
from pathlib import Path

import pytest
from flask import Flask

from pdfSplit.pdf_service import InvalidPDF, inspect_pdf
from pdfSplit.ranges import InvalidSelection, parse_page_ranges

from .helpers import pdf


def test_real_page_limit(app: Flask) -> None:
    limit = app.config["MAX_PAGES"]
    assert inspect_pdf(BytesIO(pdf(limit)), limit) == limit
    with pytest.raises(InvalidPDF, match="2000"):
        inspect_pdf(BytesIO(pdf(limit + 1)), limit)


def test_exact_quota_and_order() -> None:
    assert parse_page_ranges("2, 1 - 2", 2, max_ranges=2, max_total_pages=3) == [
        range(1, 2),
        range(0, 2),
    ]
    with pytest.raises(InvalidSelection, match="累计"):
        parse_page_ranges("1-2000, 1", 2000)
    with pytest.raises(InvalidSelection, match="最多"):
        parse_page_ranges("1,2,3", 3, max_ranges=2)


def test_runtime_dependencies_match() -> None:
    root = Path(__file__).resolve().parents[1]
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = (root / "pdfSplit" / "requirements.txt").read_text(encoding="utf-8")
    assert sorted(requirements.splitlines()) == sorted(metadata["project"]["dependencies"])


def test_inspect_from_nonzero_offset() -> None:
    stream = BytesIO(pdf(2))
    stream.seek(42)
    assert inspect_pdf(stream, 2) == 2
