import json
import re
import time
from io import BytesIO
from tempfile import SpooledTemporaryFile
from unittest.mock import patch
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from flask import Flask
from flask.testing import FlaskClient
from pypdf import PdfReader

from pdfSplit.names import display_name

from .helpers import pdf, split, token, upload


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("", b"", "请选择"),
        ("f.txt", pdf(), "只允许"),
        ("fake.pdf", b"hello", "文件头"),
        ("bad.pdf", b"%PDF-1.7\nxxx\n%%EOF", "损坏"),
        ("short.pdf", pdf().rstrip()[:-1], "不完整"),
        ("empty.pdf", pdf(0), "1 至"),
        ("count.pdf", pdf(2).replace(b"/Count 2", b"/Count 1"), "页数不一致"),
        ("tree.pdf", pdf(1).replace(b"/Pages 2 0 R", b"/Pages false"), "页树损坏"),
        ("password.pdf", pdf(password="fixture"), "加密"),
        ("empty-password.pdf", pdf(password=""), "加密"),
        ("header.pdf", b" " * 1024 + pdf(), "文件头"),
        ("tail.pdf", pdf() + b" " * 1024, "不完整"),
        ("long.pdf", pdf(6), "1 至"),
    ],
)
def test_upload_rejected(
    app: Flask, client: FlaskClient, name: str, content: bytes, message: str
) -> None:
    app.config["MAX_PAGES"] = 5
    response = client.post(
        "/upload",
        data={
            "csrf_token": token(client),
            "pdf_file": (BytesIO(content), name),
        },
        follow_redirects=True,
    )
    assert [r.location for r in response.history] == ["/"]
    assert response.status_code == 200
    assert message in response.text
    assert not app.config["STORAGE_ROOT"].exists()


def test_missing_upload(client: FlaskClient) -> None:
    response = client.post("/upload", data={"csrf_token": token(client)}, follow_redirects=True)
    assert response.status_code == 200
    assert "请选择" in response.text


def test_multiple_uploads(client: FlaskClient, app: Flask) -> None:
    response = client.post(
        "/upload",
        data={
            "csrf_token": token(client),
            "pdf_file": [(BytesIO(pdf(1)), "a.pdf"), (BytesIO(pdf(1)), "b.pdf")],
        },
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 400 and "一次只能" in response.get_json()["message"]
    assert not app.config["STORAGE_ROOT"].exists()


@pytest.mark.parametrize(
    ("mode", "fields", "pages", "expected"),
    [
        ("single", {}, 1, [[1]]),
        ("single", {}, 3, [[1], [2], [3]]),
        ("interval", {"interval": "1"}, 2, [[1], [2]]),
        ("interval", {"interval": "2"}, 5, [[1, 2], [3, 4], [5]]),
        ("interval", {"interval": "5"}, 5, [[1, 2, 3, 4, 5]]),
        ("custom", {"page_ranges": " 3 - 5, 1, 1-2, 2-2 "}, 5, [[3, 4, 5], [1], [1, 2], [2]]),
    ],
)
def test_download(
    app: Flask,
    client: FlaskClient,
    mode: str,
    fields: dict[str, str],
    pages: int,
    expected: list[list[int]],
) -> None:
    file_id = upload(client, "合同 & 简历.PDF", pages)
    folder = app.config["STORAGE_ROOT"] / "uploads" / file_id
    assert {p.name for p in folder.iterdir()} == {"source.pdf", "metadata.json"}
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["name"] == "合同 & 简历.pdf" and metadata["pages"] == pages
    url = f"/split-options/{file_id}"
    options = client.get(url)
    assert "合同 &amp; 简历.pdf" in options.text
    assert f'data-total-pages="{pages}"' in options.text
    assert 'name="filename"' not in options.text
    with split(client, file_id, mode, **fields) as response:
        assert response.mimetype == "application/zip"
        assert response.headers["Cache-Control"] == "no-store"
        assert (
            "filename*=UTF-8''" + quote("合同 & 简历_split.zip", safe="&")
            in response.headers["Content-Disposition"]
        )
        with ZipFile(BytesIO(response.data)) as archive:
            assert archive.testzip() is None
            assert len(archive.infolist()) == len(expected)
            for i, (info, numbers) in enumerate(
                zip(archive.infolist(), expected, strict=True), 1
            ):
                assert info.filename == f"合同 & 简历_{i:03d}.pdf"
                assert info.flag_bits & 0x800
                assert abs(time.time() - time.mktime((*info.date_time, 0, 0, -1))) < 10
                assert info.compress_type == ZIP_DEFLATED
                reader = PdfReader(BytesIO(archive.read(info)), strict=True)
                assert [int(page.mediabox.width) - 100 for page in reader.pages] == numbers
    assert not folder.exists()
    assert not list((app.config["STORAGE_ROOT"] / "outputs").iterdir())
    for retry in (client.get(url), split(client, file_id)):
        assert retry.status_code == 404 and "已处理或过期" in retry.text


@pytest.mark.parametrize(
    "name",
    [
        "../../报告..pdf",
        r"C:\temp\简历.pdf",
        "/..//a:b.pdf",
        "CON.pdf",
        ".pdf",
        "Lpt1.txt.pdf",
        "😀" * 100 + ".pdf",
    ],
)
def test_safe_names(client: FlaskClient, name: str) -> None:
    file_id = upload(client, name, 1)
    with split(client, file_id) as result, ZipFile(BytesIO(result.data)) as archive:
        (entry,) = archive.namelist()
        assert not any(x in entry for x in ("..", "/", "\\", ":", "CON", "Lpt1"))
        assert len(entry.encode()) < 255
        assert entry.endswith("_001.pdf")


def test_name_controls() -> None:
    assert display_name("简\u202e历\x00\n\r<>.pdf") == "简历.pdf"
    assert display_name("报告.txt") == "报告.txt.pdf"
    assert display_name("简\u2028历\u2029.PDF") == "简历.pdf"
    assert display_name("... .pdf") == "document.pdf"


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        "0",
        "0-1",
        "-1",
        "1--2",
        "1-2-3",
        "3-2",
        "5-1",
        "6",
        "1-6",
        "5,6",
        "1,",
        ",1",
        "1,,3",
        "3, ,4",
        "1.5",
        "a",
        "5-",
        "１",
        "+1",
        "01",
        "1;2",
        "1，2",
        "1" * 5000,
        "9" * 100,
        "1," * 200 + "1",
    ],
)
def test_bad_ranges(client: FlaskClient, value: str) -> None:
    file_id = upload(client)
    response = split(client, file_id, "custom", page_ranges=value)
    assert response.status_code == 400 and 'id="feedback"' in response.text
    assert client.get(f"/split-options/{file_id}").status_code == 200


@pytest.mark.parametrize(
    "value", ["", "-1", "+1", " 1", "1.0", "6", "0", "1e2", "一", "9" * 5000]
)
def test_bad_interval(client: FlaskClient, value: str) -> None:
    response = split(client, upload(client), "interval", interval=value)
    assert response.status_code == 400 and "正整数" in response.text


@pytest.mark.parametrize(
    ("mode", "fields"),
    [
        ("", {}),
        ("bad", {}),
        ("interval", {}),
        ("custom", {}),
        ("single", {}),
        ("interval", {"interval": "2"}),
        ("custom", {"page_ranges": "1-5,1-5"}),
        ("custom", {"page_ranges": "1,2,3"}),
    ],
)
def test_limits_and_retry(
    app: Flask, client: FlaskClient, mode: str, fields: dict[str, str]
) -> None:
    app.config.update(MAX_TOTAL_OUTPUT_PAGES=5, MAX_OUTPUT_FILES=2)
    file_id = upload(client)
    assert split(client, file_id, mode, **fields).status_code == 400
    with split(client, file_id, "custom", page_ranges="1-4,5") as result:
        assert result.status_code == 200


@pytest.mark.parametrize("budget", ["MAX_OUTPUT_PDF_BYTES", "MAX_OUTPUT_ZIP_BYTES"])
def test_byte_limits(app: Flask, client: FlaskClient, budget: str) -> None:
    app.config[budget] = 550
    result = split(client, upload(client))
    assert result.status_code == 400 and "体积过大" in result.text
    assert not list(app.config["STORAGE_ROOT"].glob("*/*"))


def test_damaged_after_upload(app: Flask, client: FlaskClient) -> None:
    file_id = upload(client)
    source = app.config["STORAGE_ROOT"] / "uploads" / file_id / "source.pdf"
    source.write_bytes(b"unreadable")
    assert split(client, file_id).status_code == 400
    assert not list(app.config["STORAGE_ROOT"].glob("*/*"))


def test_disconnect_releases_zip(client: FlaskClient) -> None:
    file_id = upload(client)
    with SpooledTemporaryFile(max_size=1, mode="w+b") as spool:
        with patch("pdfSplit.routes.SpooledTemporaryFile", return_value=spool):
            response = split(client, file_id)
        assert response.status_code == 200 and not spool.closed
        response.close()
        assert spool.closed


def test_failed_handoff_releases_zip(client: FlaskClient) -> None:
    file_id = upload(client)
    with SpooledTemporaryFile(max_size=1, mode="w+b") as spool:
        with (
            patch("pdfSplit.routes.SpooledTemporaryFile", return_value=spool),
            patch("pdfSplit.routes.send_file", side_effect=OSError),
            pytest.raises(OSError),
        ):
            split(client, file_id)
        assert spool.closed


@pytest.mark.parametrize("mode", ["interval", "custom"])
def test_form_redisplay(client: FlaskClient, app: Flask, mode: str) -> None:
    app.config["MAX_OUTPUT_FILES"] = 2
    file_id = upload(client)
    response = split(client, file_id, mode, interval="0", page_ranges='1,"<abc>')
    assert response.status_code == 400
    assert re.search(rf'value="{mode}"\s+checked', response.text)
    assert 'value="0"' in response.text and 'value="1,&#34;&lt;abc&gt;"' in response.text
    assert "最多 2 段" in response.text
    assert 'role="alert" aria-live' not in response.text


@pytest.mark.parametrize(
    ("prefix", "tail"),
    [
        (b"\xef\xbb\xbf", b"\x00" * 50),
        (b"% printer\n", b"\n% end of job\n"),
    ],
)
def test_compatible_pdf(client: FlaskClient, prefix: bytes, tail: bytes) -> None:
    data = prefix + pdf(2) + tail
    result = client.post(
        "/upload",
        data={"csrf_token": token(client), "pdf_file": (BytesIO(data), "scanner.pdf")},
    )
    assert result.location and result.location.startswith("/split-options/")
    with (
        split(client, result.location.split("/")[-1]) as response,
        ZipFile(BytesIO(response.data)) as archive,
    ):
        assert len(archive.infolist()) == 2
