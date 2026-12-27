"""Flask application factory."""

from collections.abc import Mapping
from pathlib import Path

from flask import Flask, request

from .config import PROCESS_KEY, defaults
from .routes import register_routes
from .security import install_security
from .storage import Storage


def create_app(test_config: Mapping[str, object] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(defaults())
    if test_config:
        app.config.update(test_config)
    key = app.secret_key
    if not key or not key.strip() or key is PROCESS_KEY:
        app.secret_key = PROCESS_KEY
        app.logger.warning(
            "PDFSPLIT_SECRET_KEY 未配置或为空，使用进程随机密钥。"
            "重启后会话将失效，多 worker 间会话和 CSRF 校验可能失败。"
        )
    elif len(key.encode() if isinstance(key, str) else key) < 32 or len(set(key)) < 4:
        app.logger.warning("PDFSPLIT_SECRET_KEY 过弱，请使用至少 32 字节的高熵随机密钥。")
    if app.config["STORAGE_ROOT"] is None:
        app.config["STORAGE_ROOT"] = Path.home() / ".pdfspilit" / "instance"
        app.logger.warning(
            "使用用户主目录暂存文件，生产环境请设置 PDFSPLIT_STORAGE_ROOT 指向私有可写目录。"
        )
    storage = Storage(
        app.config["STORAGE_ROOT"],
        app.config["UPLOAD_TTL_SECONDS"],
        app.config["COLLECT_INTERVAL_SECONDS"],
    )
    install_security(app)

    @app.before_request
    def recycle() -> None:
        if request.endpoint and request.endpoint != "static":
            storage.collect()

    register_routes(app, storage)
    return app
