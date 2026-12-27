import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from pdfSplit import create_app
from pdfSplit.app import main
from pdfSplit.config import PACKAGE
from pdfSplit.storage import Storage


def test_default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pdfSplit.config.os.access", lambda *args: True)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    app = create_app()
    assert isinstance(app.secret_key, bytes) and len(app.secret_key) == 32
    assert create_app().secret_key == app.secret_key
    assert not app.debug and app.config["HOST"] == "127.0.0.1" and app.config["PORT"] == 5000
    assert not app.config["SESSION_COOKIE_SECURE"]
    assert Storage(app.config["STORAGE_ROOT"], 60).root == PACKAGE / "instance"
    with patch("flask.Flask.run") as run:
        runpy.run_path(str(PACKAGE / "app.py"), run_name="__main__")
        run.assert_called_once_with(host="127.0.0.1", port=5000, debug=False, load_dotenv=False)
    assert not list(tmp_path.iterdir())


def test_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "store"
    for key, value in {
        "HOST": "localhost",
        "PORT": "8100",
        "DEBUG": "YeS",
        "SECRET_KEY": "from-environment",
        "STORAGE_ROOT": str(root),
        "SESSION_COOKIE_SECURE": "1",
        "UPLOAD_TTL_SECONDS": "90",
        "COLLECT_INTERVAL_SECONDS": "12",
    }.items():
        monkeypatch.setenv("PDFSPLIT_" + key, value)
    app = runpy.run_path(str(PACKAGE / "wsgi.py"), run_name="pdfSplit._wsgi_test")["app"]

    assert app.secret_key == "from-environment"
    assert app.config["UPLOAD_TTL_SECONDS"] == 90
    assert app.config["COLLECT_INTERVAL_SECONDS"] == 12
    assert "Secure" in app.test_client().get("/").headers["Set-Cookie"]
    with patch("flask.Flask.run") as run:
        main()
        run.assert_called_once_with(host="localhost", port=8100, debug=True, load_dotenv=False)
    assert not root.exists()


@pytest.mark.parametrize("blank", ["", "  \t"])
def test_blank_settings(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, blank: str
) -> None:
    monkeypatch.setattr("pdfSplit.config.os.access", lambda *args: True)
    for key in (
        "SECRET_KEY",
        "STORAGE_ROOT",
        "HOST",
        "PORT",
        "UPLOAD_TTL_SECONDS",
        "COLLECT_INTERVAL_SECONDS",
    ):
        monkeypatch.setenv("PDFSPLIT_" + key, blank)
    app = create_app()
    assert isinstance(app.secret_key, bytes) and len(app.secret_key) == 32
    assert "多 worker" in caplog.text and "重启" in caplog.text
    assert app.config["HOST"] == "127.0.0.1" and app.config["PORT"] == 5000
    assert app.config["UPLOAD_TTL_SECONDS"] == 1800
    assert app.config["COLLECT_INTERVAL_SECONDS"] == 20
    assert app.config["STORAGE_ROOT"] == PACKAGE / "instance"


@pytest.mark.parametrize("weak", ["short-key", "x" * 40])
def test_secret_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, weak: str
) -> None:
    monkeypatch.setenv("PDFSPLIT_SECRET_KEY", f"  {weak} ")
    assert create_app().secret_key == weak
    assert "过弱" in caplog.text and weak not in caplog.text


def test_installed_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    package = tmp_path / "site-packages" / "pdfSplit"
    monkeypatch.setattr("pdfSplit.config.PACKAGE", package)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    app = create_app()
    root = app.config["STORAGE_ROOT"]
    assert root == tmp_path / ".pdfspilit" / "instance"
    assert "PDFSPLIT_STORAGE_ROOT" in caplog.text
    assert not root.exists()
    monkeypatch.setenv("PDFSPLIT_STORAGE_ROOT", "  private ")
    assert Storage(create_app().config["STORAGE_ROOT"], 60).root == PACKAGE / "private"


@pytest.mark.parametrize("root", [PACKAGE, PACKAGE.parent, Path(".")])
def test_unsafe_storage_root(root: Path) -> None:
    with pytest.raises(ValueError, match="应用包"):
        Storage(root, 60)


@pytest.mark.parametrize("root", ["static", "static/private", "templates", "templates/private"])
def test_application_resources_are_not_storage(root: str) -> None:
    with pytest.raises(ValueError, match="静态资源或模板"):
        create_app({"STORAGE_ROOT": root})


def test_read_only_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pdfSplit.config.os.access", lambda *args: False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert create_app().config["STORAGE_ROOT"] == tmp_path / ".pdfspilit" / "instance"
