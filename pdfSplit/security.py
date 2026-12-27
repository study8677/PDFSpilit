import hmac
import re
import secrets

from flask import Flask, Response, abort, request, session

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; form-action 'self'; base-uri 'self'; frame-ancestors 'none'"
)


def owner() -> str:
    return str(session.setdefault("owner", secrets.token_hex(32)))


def csrf_token() -> str:
    return str(session.setdefault("csrf_token", secrets.token_urlsafe(32)))


def install_security(app: Flask) -> None:
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf() -> None:
        if request.method not in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            expected = session.get("csrf_token")
            if not isinstance(expected, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{43}", expected
            ):
                abort(403)
            supplied = request.form.get("csrf_token", "")
            if not supplied.isascii() or not hmac.compare_digest(expected, supplied):
                abort(403)

    @app.after_request
    def secure(response: Response) -> Response:
        response.headers.update(
            {
                "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            }
        )
        if request.endpoint != "static" or response.status_code >= 400:
            response.headers["Cache-Control"] = "no-store"
        return response
