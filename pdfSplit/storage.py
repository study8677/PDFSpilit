"""Private storage. Only the service account may write under the configured root."""

import hmac
import json
import logging
import math
import os
import re
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import IO
from uuid import uuid4

from .config import PACKAGE

_ID = re.compile("[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")
# The old Windows TemporaryFile default was tmp plus eight random characters.
_SPOOL = re.compile(r"(?:pdfsplit-[a-z0-9_]{8}\.tmp|tmp[a-z0-9_]{8})")
log = logging.getLogger(__name__)


class Unavailable(Exception):
    """Absent, expired, already claimed and unauthorized IDs look identical."""


def _child(base: Path, name: str) -> Path:
    candidate = base / name
    try:
        if candidate.is_symlink():
            raise Unavailable
        resolved = candidate.resolve()
    except (OSError, RuntimeError) as exc:
        # Older pathlib versions report a symlink loop as RuntimeError.
        raise Unavailable from exc
    # Reject aliases even when they point at another upload inside this root.
    if not resolved.is_relative_to(base) or resolved != candidate or resolved.parent != base:
        raise Unavailable
    return resolved


@dataclass(frozen=True)
class Document:
    owner: str
    name: str
    pages: int
    created_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.pages, int)
            or isinstance(self.pages, bool)
            or self.pages < 1
            or not isinstance(self.name, str)
            or not isinstance(self.owner, str)
            or not isinstance(self.created_at, (int, float))
            or isinstance(self.created_at, bool)
            or not math.isfinite(self.created_at)
        ):
            raise ValueError("无效的文档元数据")


class Storage:
    def __init__(self, root: str | Path, ttl: int, collect_interval: int = 20):
        self.root = (PACKAGE / root).resolve()
        if PACKAGE.is_relative_to(self.root):
            raise ValueError("存储根目录不能是应用包目录或其父目录")
        if any(
            self.root.is_relative_to((PACKAGE / d).resolve()) for d in ("static", "templates")
        ):
            raise ValueError("存储根目录不能位于静态资源或模板目录中")
        if ttl <= 0:
            raise ValueError("上传有效期必须大于 0 秒")
        if collect_interval < 0:
            raise ValueError("清理间隔不能为负数")
        self.ttl = ttl
        self.collect_interval = collect_interval
        self._next_collection = 0.0
        self._collect_lock = Lock()

    @property
    def outputs(self) -> Path:
        return _child(self.root, "outputs")

    @property
    def uploads(self) -> Path:
        return _child(self.root, "uploads")

    def _remove(self, directory: Path) -> None:
        try:
            shutil.rmtree(directory)
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("临时目录清理失败，将在过期后重试")

    def collect(self) -> None:
        if not self._collect_lock.acquire(blocking=False):
            return
        try:
            now = time.monotonic()
            if now < self._next_collection:
                return
            self._next_collection = now + self.collect_interval
            self._collect_expired()
        finally:
            self._collect_lock.release()

    def _collect_expired(self) -> None:
        cutoff = time.time() - self.ttl
        for name in ("uploads", "outputs"):
            try:
                folder = _child(self.root, name)
                for entry in folder.iterdir():
                    try:
                        if _ID.fullmatch(entry.name):
                            directory = _child(folder, entry.name)
                            if directory.is_dir() and directory.stat().st_mtime <= cutoff:
                                self._remove(directory)
                        elif name == "outputs" and _SPOOL.fullmatch(entry.name):
                            spool = _child(folder, entry.name)
                            if spool.is_file() and spool.stat().st_mtime <= cutoff:
                                spool.unlink()
                    except FileNotFoundError:
                        continue
                    except (OSError, Unavailable):
                        log.warning("临时条目清理失败，稍后重试")
            except FileNotFoundError:
                continue
            except (OSError, Unavailable):
                log.warning("临时目录不可用，稍后重试清理")

    def save(self, stream: IO[bytes], document: Document) -> str:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.uploads.mkdir(mode=0o700, exist_ok=True)
        self.outputs.mkdir(mode=0o700, exist_ok=True)
        file_id = uuid4().hex
        directory = _child(self.uploads, file_id)
        directory.mkdir(mode=0o700)
        try:
            stream.seek(0)
            with _child(directory, "source.pdf").open("xb") as dest:
                shutil.copyfileobj(stream, dest)
            with _child(directory, "metadata.json").open("x", encoding="utf-8") as meta:
                json.dump(asdict(document), meta, ensure_ascii=False)
        except BaseException:
            self._remove(directory)
            raise
        return file_id

    def lookup(self, file_id: str, owner: str) -> Document:
        if not _ID.fullmatch(file_id):
            raise Unavailable
        directory = _child(self.uploads, file_id)
        try:
            if directory.stat().st_mtime <= time.time() - self.ttl:
                raise Unavailable
            data = _child(directory, "metadata.json").read_text(encoding="utf-8")
            document = Document(**json.loads(data))
            if (
                not hmac.compare_digest(document.owner.encode(), owner.encode())
                or document.created_at <= time.time() - self.ttl
                or not _child(directory, "source.pdf").is_file()
            ):
                raise Unavailable
            return document
        except (OSError, TypeError, ValueError, OverflowError) as exc:
            raise Unavailable from exc

    @contextmanager
    def claim(self, file_id: str, owner: str) -> Iterator[IO[bytes]]:
        self.lookup(file_id, owner)
        pending = _child(self.uploads, file_id)
        active = _child(self.outputs, file_id)
        # Same filesystem. Concurrent requests cannot both move the source.
        try:
            if os.utime in os.supports_follow_symlinks:
                os.utime(pending, None, follow_symlinks=False)
            else:
                # Windows before Python 3.13. _child already rejected aliases.
                os.utime(pending, None)
            pending.rename(active)
        except OSError as exc:
            raise Unavailable from exc
        try:
            with _child(active, "source.pdf").open("rb") as source:
                yield source
        finally:
            self._remove(active)
