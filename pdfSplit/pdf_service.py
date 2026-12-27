"""PDF parsing and bounded ZIP output. No web or path dependencies."""

import time
from typing import IO, cast
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pypdf import PdfReader, PdfWriter, apply_configuration, get_configuration
from pypdf.generic import DictionaryObject, NumberObject

from .names import display_name


class InvalidPDF(ValueError):
    """A safe, user-facing PDF error."""


class OutputLimit(ValueError):
    """The compressed or uncompressed output budget was exhausted."""


def _tree_limit(max_pages: int) -> int:
    # Bound traversal independently of the declared leaf count. Allow internal
    # nodes and a deep path even for documents with very few pages.
    return min(get_configuration().page_tree_maximum_entries, 4 * max_pages + 100)


def inspect_pdf(stream: IO[bytes], max_pages: int) -> int:
    stream.seek(0)
    if b"%PDF-" not in stream.read(1024):
        raise InvalidPDF("文件头无效，请选择真正的 PDF 文件。")
    size = stream.seek(0, 2)
    stream.seek(max(0, size - 1024))
    if b"%%EOF" not in stream.read(1024):
        raise InvalidPDF("PDF 文件不完整，请重新导出。")
    stream.seek(0)
    try:
        with (
            apply_configuration(page_tree_maximum_entries=_tree_limit(max_pages)),
            PdfReader(stream, strict=False) as reader,
        ):
            if reader.is_encrypted:
                raise InvalidPDF("暂不支持加密或受密码保护的 PDF。")
            tree = cast(DictionaryObject, reader.trailer["/Root"])["/Pages"]
            if not isinstance(tree, DictionaryObject):
                raise InvalidPDF("PDF 页树损坏。")
            # Reject a declared oversize document before flattening the page tree.
            pages = tree["/Count"]
            if not isinstance(pages, NumberObject) or not 1 <= pages <= max_pages:
                raise InvalidPDF(f"仅支持 1 至 {max_pages} 页的 PDF。")
            if len(reader.pages) != pages:
                raise InvalidPDF("PDF 页数不一致，文件可能已损坏。")
    except InvalidPDF:
        raise
    except Exception as exc:
        # Malformed object trees can also raise built-in exceptions in pypdf.
        raise InvalidPDF("无法解析 PDF，文件可能已损坏。") from exc
    return int(pages)


class _LimitedWriter:
    """Forward-only sink shared by ZipFile and PdfWriter. Offsets start at zero."""

    def __init__(self, stream: IO[bytes], limit: int):
        self.stream = stream
        self.remaining = limit
        self.position = 0

    def tell(self) -> int:
        return self.position

    def write(self, data: bytes) -> int:
        if len(data) > self.remaining:
            raise OutputLimit("拆分结果体积过大，请重新上传并减少输出页数。")
        n = self.stream.write(data)
        self.remaining -= n
        self.position += n
        return n

    def flush(self) -> None:
        self.stream.flush()


def write_archive(
    source: IO[bytes],
    destination: IO[bytes],
    filename: str,
    groups: list[range],
    *,
    max_pages: int,
    max_zip_bytes: int,
    max_pdf_bytes: int,
) -> None:
    stem = display_name(filename)[:-4]
    archive = _LimitedWriter(destination, max_zip_bytes)
    try:
        with (
            apply_configuration(page_tree_maximum_entries=_tree_limit(max_pages)),
            PdfReader(source, strict=False) as reader,
            ZipFile(cast(IO[bytes], archive), "w", compression=ZIP_DEFLATED) as zf,
        ):
            for number, group in enumerate(groups, 1):
                writer = PdfWriter()
                for index in group:
                    writer.add_page(reader.pages[index])
                info = ZipInfo(f"{stem}_{number:03d}.pdf", time.localtime()[:6])
                info.compress_type = ZIP_DEFLATED
                with zf.open(info, "w") as member:
                    entry = _LimitedWriter(member, max_pdf_bytes)
                    writer.write_stream(cast(IO[bytes], entry))
                    max_pdf_bytes = entry.remaining
    except (OutputLimit, OSError):
        raise
    except Exception as exc:
        raise InvalidPDF("无法拆分此 PDF，请检查文件后重新上传。") from exc
    destination.seek(0)
