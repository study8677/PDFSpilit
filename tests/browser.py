"""Run the Chrome regression suite against an isolated local application."""

import secrets
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from werkzeug.serving import make_server

from pdfSplit import create_app

from .helpers import pdf


def main() -> None:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Install Node.js to run the browser suite")
    with TemporaryDirectory() as root:
        app = create_app(
            {
                "STORAGE_ROOT": root,
                "SECRET_KEY": secrets.token_bytes(32),
                "MAX_OUTPUT_FILES": 2,
            }
        )
        sample = Path(root) / "合同.pdf"
        sample.write_bytes(pdf(3))
        with make_server("127.0.0.1", 0, app) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                subprocess.run(  # noqa: S603
                    [
                        node,
                        "tests/browser.cjs",
                        f"http://127.0.0.1:{server.server_port}",
                        sample,
                    ],
                    check=True,
                    timeout=90,
                )
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
