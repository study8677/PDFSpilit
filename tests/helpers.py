import re
from io import BytesIO
from uuid import UUID

from flask.testing import FlaskClient
from pypdf import PdfWriter
from werkzeug.test import TestResponse


def pdf(pages: int = 5, *, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for index in range(1, pages + 1):
        writer.add_blank_page(width=100 + index, height=200)
    if password is not None:
        writer.encrypt(password, "owner")
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def token(client: FlaskClient) -> str:
    form = client.get("/").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([a-zA-Z0-9_-]{43})"', form)
    assert match
    return match[1]


def upload(client: FlaskClient, name: str = "测试文档.pdf", pages: int = 5) -> str:
    response = client.post(
        "/upload",
        data={
            "pdf_file": (BytesIO(pdf(pages)), name),
            "csrf_token": token(client),
        },
    )
    assert response.status_code == 302
    file_id = response.headers["Location"].removeprefix("/split-options/")
    assert UUID(file_id).version == 4 and UUID(file_id).hex == file_id
    return file_id


def split(
    client: FlaskClient, file_id: str, mode: str = "single", **fields: str
) -> TestResponse:
    return client.post(
        "/split",
        data={
            "csrf_token": token(client),
            "file_id": file_id,
            "split_type": mode,
            **fields,
        },
    )
