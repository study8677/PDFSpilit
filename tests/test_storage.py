import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from flask import Flask
from flask.testing import FlaskClient

from pdfSplit.storage import Document, Storage, Unavailable

from .helpers import split, upload


def make_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account lacks the privilege to create symbolic links")
        raise


def test_expiry(app: Flask, client: FlaskClient) -> None:
    first = upload(client)
    second = upload(client)
    root = app.config["STORAGE_ROOT"]
    old = root / "uploads" / first
    abandoned = root / "outputs" / uuid4().hex
    abandoned.mkdir()
    unrelated = root / "outputs" / "keep"
    unrelated.mkdir()
    for directory in (old, abandoned, unrelated):
        os.utime(directory, (1, 1))
    with pytest.raises(Unavailable):
        Storage(root, 60).lookup(first, "any")
    assert client.get("/").status_code == 200
    assert not old.exists() and not abandoned.exists()
    assert unrelated.exists()
    assert client.get(f"/split-options/{second}").status_code == 200
    assert split(client, first).status_code == 404


@pytest.mark.parametrize("target", ["source.pdf", "metadata.json", "directory"])
def test_symlink_refused(app: Flask, client: FlaskClient, tmp_path: Path, target: str) -> None:
    sibling = tmp_path / "outside"
    sibling.mkdir()
    file_id = upload(client)
    directory = app.config["STORAGE_ROOT"] / "uploads" / file_id
    if target == "directory":
        directory.rename(sibling / "copy")
        make_link(directory, sibling / "copy")
    else:
        path = directory / target
        path.rename(sibling / target)
        make_link(path, sibling / target)
    assert split(client, file_id).status_code == 404
    assert list(sibling.iterdir())


def test_concurrent_claim(tmp_path: Path) -> None:
    storage = Storage(tmp_path, 60)
    file_id = storage.save(BytesIO(b"example"), Document("user", "test.pdf", 1))
    ready = Barrier(2)

    def consume() -> bytes:
        ready.wait(timeout=5)
        try:
            with storage.claim(file_id, "user") as stream:
                return stream.read()
        except Unavailable:
            return b""

    with ThreadPoolExecutor(2) as workers:
        claims = [workers.submit(consume) for _ in range(2)]
        assert sorted(task.result() for task in claims) == [b"", b"example"]
    assert not list(tmp_path.glob("*/*"))


def test_failures(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(ValueError, match="有效期"):
        Storage(tmp_path, 0)
    storage = Storage(tmp_path, 60, collect_interval=0)
    document = Document("owner", "doc.pdf", 1)
    with patch("shutil.copyfileobj", side_effect=OSError), pytest.raises(OSError):
        storage.save(BytesIO(), document)
    assert not list(storage.uploads.iterdir())
    file_id = storage.save(BytesIO(), document)
    with (
        patch.object(Path, "rename", side_effect=FileNotFoundError),
        pytest.raises(Unavailable),
        storage.claim(file_id, "owner"),
    ):
        pytest.fail("already consumed")
    directory = storage.uploads / file_id
    (directory / "metadata.json").write_text("{", encoding="utf-8")
    with pytest.raises(Unavailable):
        storage.lookup(file_id, "owner")
    os.utime(directory, (1, 1))
    with patch("shutil.rmtree", side_effect=PermissionError):
        storage.collect()
    assert "清理失败" in caplog.text
    with patch("shutil.rmtree", side_effect=FileNotFoundError):
        storage.collect()
    storage.collect()
    assert not directory.exists()
    with patch.object(Path, "iterdir", side_effect=PermissionError):
        storage.collect()
    assert "目录不可用" in caplog.text


def test_expired_metadata_and_invalid_types(tmp_path: Path) -> None:
    store = Storage(tmp_path, 60)
    with pytest.raises(ValueError, match="元数据"):
        Document("owner", "file.pdf", 0)
    file_id = store.save(BytesIO(), Document("owner", "file.pdf", 1, created_at=1))
    with pytest.raises(Unavailable):
        store.lookup(file_id, "owner")


def test_parent_directory_alias(tmp_path: Path) -> None:
    store = Storage(tmp_path / "storage", 60)
    store.root.mkdir()
    target = tmp_path / "outside"
    target.mkdir()
    make_link(store.root / "uploads", target)
    with pytest.raises(Unavailable):
        store.save(BytesIO(), Document("owner", "file.pdf", 1))
    assert not list(target.iterdir())


def test_replaced_storage_root(tmp_path: Path) -> None:
    root = tmp_path / "private"
    root.mkdir()
    store = Storage(root, 60)
    original = tmp_path / "original"
    root.rename(original)
    make_link(root, original)
    with pytest.raises(Unavailable):
        store.save(BytesIO(), Document("owner", "file.pdf", 1))
    assert not list(original.iterdir())


def test_collect_interval_and_lock(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="清理间隔"):
        Storage(tmp_path, 60, -1)
    store = Storage(tmp_path, 60, 20)
    with patch("pdfSplit.storage.time.monotonic", side_effect=[10, 29, 30]):
        store.collect()
        file_id = store.save(BytesIO(), Document("owner", "file.pdf", 1))
        path = store.uploads / file_id
        os.utime(path, (1, 1))
        store.collect()
        with pytest.raises(Unavailable):
            store.lookup(file_id, "owner")
        with store._collect_lock:
            store.collect()
        assert path.exists()
        store.collect()
        assert not path.exists()


@pytest.mark.parametrize("failure", [FileNotFoundError, PermissionError, Unavailable])
def test_collect_continues_after_race(tmp_path: Path, failure: type[Exception]) -> None:
    store = Storage(tmp_path, 60)
    store.uploads.mkdir()
    first, second = (store.uploads / uuid4().hex for _ in range(2))
    for entry in (first, second):
        entry.mkdir()
        os.utime(entry, (1, 1))
    original = Path.is_dir

    def race(path: Path) -> bool:
        if path == first:
            raise failure
        return original(path)

    with (
        patch.object(Path, "iterdir", side_effect=[iter([first, second]), iter([])]),
        patch.object(Path, "is_dir", race),
    ):
        store.collect()
    assert first.exists() and not second.exists()


def test_expired_spools_only(tmp_path: Path) -> None:
    store = Storage(tmp_path, 60)
    store.outputs.mkdir()
    store.uploads.mkdir()
    expired = [store.outputs / "pdfsplit-ab_123cd.tmp", store.outputs / "tmp9ab_3yxz"]
    keep = [
        store.uploads / expired[0].name,
        store.outputs / "unrelated.tmp",
        store.outputs / "tmp.txt",
        store.outputs / uuid4().hex,
    ]
    for entry in expired + keep:
        entry.touch()
        os.utime(entry, (1, 1))
    fresh = store.outputs / "pdfsplit-ab_123ce.tmp"
    fresh.touch()
    store.collect()
    assert not any(path.exists() for path in expired)
    assert fresh.exists() and all(path.exists() for path in keep)


def test_in_root_alias(tmp_path: Path) -> None:
    store = Storage(tmp_path, 60)
    file_id = store.save(BytesIO(b"doc"), Document("owner", "file.pdf", 1))
    alias = store.uploads / uuid4().hex
    make_link(alias, store.uploads / file_id)
    with pytest.raises(Unavailable):
        store.lookup(alias.name, "owner")
    store.collect()
    assert store.lookup(file_id, "owner").pages == 1


@pytest.mark.parametrize("supported", [False, True])
def test_claim_utime_capability(tmp_path: Path, supported: bool) -> None:
    store = Storage(tmp_path, 60)
    file_id = store.save(BytesIO(b"doc"), Document("owner", "file.pdf", 1))
    with (
        patch("os.utime") as touch,
        patch("os.supports_follow_symlinks", {touch} if supported else set()),
    ):
        with store.claim(file_id, "owner") as stream:
            assert stream.read() == b"doc"
        path = store.uploads / file_id
        if supported:
            touch.assert_called_once_with(path, None, follow_symlinks=False)
        else:
            touch.assert_called_once_with(path, None)


def test_boolean_page_count() -> None:
    with pytest.raises(ValueError, match="元数据"):
        Document("owner", "file.pdf", True)


@pytest.mark.parametrize("timestamp", [float("nan"), float("inf"), True])
def test_invalid_upload_time(timestamp: float) -> None:
    with pytest.raises(ValueError, match="元数据"):
        Document("owner", "file.pdf", 1, created_at=timestamp)


@pytest.mark.parametrize("error", [RuntimeError, PermissionError])
def test_unresolvable_storage_path(tmp_path: Path, error: type[Exception]) -> None:
    store = Storage(tmp_path, 60)
    with patch.object(Path, "resolve", side_effect=error), pytest.raises(Unavailable):
        store.lookup(uuid4().hex, "owner")
