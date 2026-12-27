"""Direct script and installed CLI entry point."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pdfSplit import create_app


def main() -> None:
    app = create_app()
    app.run(
        host=app.config["HOST"], port=app.config["PORT"], debug=app.debug, load_dotenv=False
    )


if __name__ == "__main__":
    main()
