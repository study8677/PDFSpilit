import os
import secrets
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pdfSplit import create_app


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("PDFSPLIT_"):
            monkeypatch.delenv(key)


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    return create_app(
        {
            "TESTING": True,
            "STORAGE_ROOT": tmp_path / "store",
            "SECRET_KEY": secrets.token_bytes(32),
            "UPLOAD_TTL_SECONDS": 60,
            "COLLECT_INTERVAL_SECONDS": 0,
        }
    )


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()
