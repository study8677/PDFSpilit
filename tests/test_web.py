import re
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import pytest
from flask import Flask, Request, abort
from flask.testing import FlaskClient

from .helpers import pdf, split, token, upload


@pytest.mark.parametrize("url", ["/upload", "/split"])
@pytest.mark.parametrize("supplied", [None, "", "bad", "中文"])
def test_csrf(client: FlaskClient, url: str, supplied: str | None) -> None:
    token(client)
    response = client.post(url, data={} if supplied is None else {"csrf_token": supplied})
    assert response.status_code == 403 and "安全验证失败" in response.text


def test_ownership(app: Flask, client: FlaskClient) -> None:
    other = app.test_client()
    first = upload(client, pages=1)
    second = upload(other, pages=2)
    assert first != second
    assert (
        other.post("/split", data={"csrf_token": token(client), "file_id": first}).status_code
        == 403
    )
    assert other.get(f"/split-options/{first}").status_code == 404
    assert split(other, first).status_code == 404
    assert split(client, second).status_code == 404
    for browser, file_id, expected in ((client, first, 1), (other, second, 2)):
        with split(browser, file_id) as response, ZipFile(BytesIO(response.data)) as archive:
            assert len(archive.infolist()) == expected


def test_invalid_identifiers(client: FlaskClient, tmp_path: Path) -> None:
    sentinel = tmp_path / "other.pdf"
    original = pdf()
    sentinel.write_bytes(original)
    for bad in [
        str(sentinel),
        "../other.pdf",
        r"..\other.pdf",
        "0" * 32,
        uuid4().hex + "\n",
        uuid4().hex.upper(),
        "a" * 33,
        "x.pdf",
    ]:
        assert client.get("/split-options/" + bad).status_code == 404
        assert split(client, bad, filename=str(sentinel)).status_code == 404
    assert (
        client.post(
            "/split", data={"filename": str(sentinel), "csrf_token": token(client)}
        ).status_code
        == 400
    )
    assert sentinel.read_bytes() == original
    assert not (tmp_path / "other").exists()


def test_security_headers_and_error_pages(client: FlaskClient, app: Flask) -> None:
    app.config.update(MAX_CONTENT_LENGTH=1024, PROPAGATE_EXCEPTIONS=False)
    csrf = token(client)
    with patch("pdfSplit.routes.owner", side_effect=RuntimeError("private detail")):
        server_error = client.get("/")
    too_large = client.post(
        "/upload", data={"csrf_token": csrf, "pdf_file": (BytesIO(b"x" * 2048), "a.pdf")}
    )
    wrong_method = client.get("/upload")
    assert "POST" in wrong_method.headers["Allow"]
    for code, response in [
        (200, client.get("/")),
        (400, client.post("/split", data={"csrf_token": csrf})),
        (403, client.post("/upload")),
        (404, client.get("/missing")),
        (405, wrong_method),
        (413, too_large),
        (500, server_error),
    ]:
        assert response.status_code == code
        assert "private detail" not in response.text
        if code != 200:
            assert f"请求失败 · {code}" in response.text and 'href="/"' in response.text
        headers = response.headers
        assert headers["Cache-Control"] == "no-store"
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "no-referrer"
        assert "camera=()" in headers["Permissions-Policy"]
        assert headers["Content-Security-Policy"] == (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; form-action 'self'; base-uri 'self'; frame-ancestors 'none'"
        )


def test_local_accessible_pages(client: FlaskClient) -> None:
    home = client.get("/")
    cookie = home.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    options = client.get("/split-options/" + upload(client))
    assert options.text.count('type="radio"') == 3
    assert "<fieldset" in options.text and "<legend>" in options.text
    assert 'accept=".pdf,application/pdf"' in home.text
    for response in [home, options, client.get("/404")]:
        html = response.text
        assert '<script src="/static/app.js" defer></script>' in html
        assert 'href="/static/app.css"' in html
        assert not re.search(
            r"<style|\s(?:on\w+|style)\s*=|https?://|<script(?! src=)", html, re.I
        )
        assert "<main>" in html and html.count("<h1>") == 1
    with client.get("/static/app.css") as css, client.get("/static/app.js") as js:
        styles = css.get_data(as_text=True)
        script = js.get_data(as_text=True)
        assert "prefers-reduced-motion" in styles and ":focus-visible" in styles
        assert "alert(" not in script and "innerHTML" not in script and "drop" in script


def test_flash_escaping(client: FlaskClient) -> None:
    with client.session_transaction() as session:
        session["_flashes"] = [('other" bad', "<em>content</em>")]
    html = client.get("/").text
    assert "notice info" in html and "&lt;em&gt;" in html
    assert 'other" bad' not in html


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
@pytest.mark.parametrize("invalid", [None, "", "无效", 5])
def test_no_form_parsing_without_valid_session(
    client: FlaskClient, method: str, invalid: object
) -> None:
    if invalid is not None:
        with client.session_transaction() as session:
            session["csrf_token"] = invalid
    with patch.object(
        Request, "_load_form_data", side_effect=AssertionError("parsed before CSRF")
    ):
        response = client.open(
            "/upload", method=method, data={"pdf_file": (BytesIO(b"x"), "a.pdf")}
        )
    assert response.status_code == 403


def test_method_without_allow(app: Flask, client: FlaskClient) -> None:
    @app.get("/refused")
    def refused() -> str:
        abort(405)

    response = client.get("/refused")
    assert response.status_code == 405 and "Allow" not in response.headers


def test_static_headers(client: FlaskClient) -> None:
    home = client.get("/")
    with client.get("/static/app.css") as css, client.get("/static/missing") as missing:
        assert css.status_code == 200 and not css.cache_control.no_store
        assert missing.status_code == 404 and missing.cache_control.no_store
        for key in (
            "Content-Security-Policy",
            "X-Content-Type-Options",
            "X-Frame-Options",
            "Referrer-Policy",
            "Permissions-Policy",
        ):
            assert css.headers[key] == missing.headers[key] == home.headers[key]


def test_form_parts_limit(app: Flask, client: FlaskClient) -> None:
    data = {f"field{i}": "value" for i in range(app.config["MAX_FORM_PARTS"])}
    data["csrf_token"] = token(client)
    result = client.post("/upload", data=data, content_type="multipart/form-data")
    assert result.status_code == 413 and "请求过大" in result.text


def test_fetch_flow(client: FlaskClient) -> None:
    headers = {"Accept": "application/json"}
    csrf = token(client)
    assert client.post("/split", headers=headers).status_code == 403
    invalid = client.post("/upload", headers=headers, data={"csrf_token": csrf})
    assert invalid.status_code == 400 and "请选择" in invalid.get_json()["message"]
    upload_response = client.post(
        "/upload",
        headers=headers,
        data={"csrf_token": csrf, "pdf_file": (BytesIO(pdf()), "demo.pdf")},
    )
    location = upload_response.get_json()["location"]
    assert location.startswith("/split-options/")
    data = {"csrf_token": csrf, "file_id": location.split("/")[-1], "split_type": "custom"}
    invalid = client.post("/split", headers=headers, data=data)
    assert invalid.status_code == 400 and "正整数" in invalid.get_json()["message"]
    data["page_ranges"] = "1-2"
    with client.post("/split", headers=headers, data=data) as result:
        assert result.mimetype == "application/zip"
        with ZipFile(BytesIO(result.data)) as archive:
            assert archive.namelist() == ["demo_001.pdf"]
    missing = client.post("/split", headers=headers, data=data)
    assert missing.status_code == 404 and "重新上传" in missing.get_json()["message"]
