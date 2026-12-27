from contextlib import ExitStack
from tempfile import SpooledTemporaryFile

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException

from .names import display_name
from .pdf_service import InvalidPDF, OutputLimit, inspect_pdf, write_archive
from .ranges import InvalidSelection, plan_split
from .security import owner
from .storage import Document, Storage, Unavailable

_MESSAGES = {
    400: "请求内容有误，请检查输入后重试。",
    403: "表单安全验证失败，请返回首页刷新后重试。",
    404: "页面不存在，或文件已处理或过期，请重新上传。",
    405: "此页面不支持该请求方式。",
    413: "上传请求过大，请选择较小的 PDF 文件。",
    500: "服务器暂时无法完成处理，请稍后重试。",
}


def register_routes(app: Flask, storage: Storage) -> None:
    config = app.config

    def failure(code: int, message: str) -> Response:
        if request.accept_mimetypes.best == "application/json":
            response = jsonify(message=message)
            response.status_code = code
            return response
        return app.response_class(
            render_template("error.html", code=code, message=message), status=code
        )

    def error_page(error: HTTPException) -> Response:
        code = error.code or 500
        response = failure(code, _MESSAGES[code])
        if code == 405 and (allow := error.get_response().headers.get("Allow")):
            response.headers["Allow"] = allow
        return response

    for code in _MESSAGES:
        app.register_error_handler(code, error_page)

    @app.errorhandler(Unavailable)
    def unavailable(error: Unavailable) -> ResponseReturnValue:
        return failure(404, _MESSAGES[404])

    @app.get("/")
    def index() -> str:
        owner()
        return render_template("index.html")

    @app.post("/upload")
    def upload_file() -> ResponseReturnValue:
        try:
            if sum(1 for _ in request.files.items(multi=True)) > 1:
                raise InvalidPDF("一次只能上传一份 PDF 文件。")
            file = request.files.get("pdf_file")
            if not file or not file.filename:
                raise InvalidPDF("请选择文件。")
            if not file.filename.lower().endswith(".pdf"):
                raise InvalidPDF("只允许上传 PDF 文件。")
            pages = inspect_pdf(file.stream, config["MAX_PAGES"])
            document = Document(owner(), display_name(file.filename), pages)
            file_id = storage.save(file.stream, document)
        except InvalidPDF as exc:
            if request.accept_mimetypes.best == "application/json":
                return failure(400, str(exc))
            flash(str(exc), "error")
            return redirect(url_for("index"))
        location = url_for("split_options", file_id=file_id)
        if request.accept_mimetypes.best == "application/json":
            return jsonify(location=location)
        return redirect(location)

    @app.get("/split-options/<file_id>")
    def split_options(file_id: str) -> str:
        document = storage.lookup(file_id, owner())
        return render_template("split_options.html", file_id=file_id, document=document)

    @app.post("/split")
    def split_pdf() -> ResponseReturnValue:
        file_id = request.form.get("file_id", "")
        if not file_id:
            abort(400)
        user = owner()
        document = storage.lookup(file_id, user)
        try:
            groups = plan_split(
                request.form.get("split_type", ""),
                document.pages,
                ranges=request.form.get("page_ranges", ""),
                interval=request.form.get("interval", ""),
                max_ranges=config["MAX_RANGES"],
                max_files=config["MAX_OUTPUT_FILES"],
                max_pages=config["MAX_TOTAL_OUTPUT_PAGES"],
            )
        except InvalidSelection as exc:
            if request.accept_mimetypes.best == "application/json":
                return failure(400, str(exc))
            return render_template(
                "split_options.html",
                file_id=file_id,
                document=document,
                error=str(exc),
                split_type=request.form.get("split_type"),
                page_ranges=request.form.get("page_ranges", ""),
                interval=request.form.get("interval", "1"),
            ), 400

        try:
            with ExitStack() as resources:
                spool = resources.enter_context(
                    SpooledTemporaryFile(
                        max_size=8 * 1024 * 1024,
                        mode="w+b",
                        dir=str(storage.outputs),
                        prefix="pdfsplit-",
                        suffix=".tmp",
                    )
                )
                with storage.claim(file_id, user) as source:
                    write_archive(
                        source,
                        spool,
                        document.name,
                        groups,
                        max_pages=config["MAX_PAGES"],
                        max_zip_bytes=config["MAX_OUTPUT_ZIP_BYTES"],
                        max_pdf_bytes=config["MAX_OUTPUT_PDF_BYTES"],
                    )
                response = send_file(
                    spool,
                    mimetype="application/zip",
                    as_attachment=True,
                    download_name=f"{display_name(document.name)[:-4]}_split.zip",
                    conditional=False,
                    etag=False,
                )
                # The WSGI file wrapper closes the spool on completion or disconnect.
                resources.pop_all()
                return response
        except (InvalidPDF, OutputLimit) as exc:
            return failure(400, str(exc))
