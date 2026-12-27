import json
import runpy
import sys
from io import StringIO
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("branches", "exit_code", "message"),
    [
        (98000, 0, "PASS Branches 98000/100000 (98.00%)"),
        (97999, 1, "FAIL Branches 97999/100000 (97.99%)"),
    ],
)
def test_independent_threshold(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    branches: int,
    exit_code: int,
    message: str,
) -> None:
    totals = {
        "covered_lines": 100,
        "num_statements": 100,
        "covered_branches": branches,
        "num_branches": 100000,
    }
    monkeypatch.setattr(sys, "stdin", StringIO(json.dumps({"totals": totals})))
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools" / "check_coverage.py"))
    assert result.value.code == exit_code
    report = capsys.readouterr().out
    assert "PASS Lines" in report and message in report
