"""Gate lines and branches separately so one cannot hide a gap in the other."""

import json
import sys
import tomllib
from pathlib import Path

project = Path(__file__).resolve().parents[1] / "pyproject.toml"
config = tomllib.loads(project.read_text(encoding="utf-8"))
threshold = config["tool"]["coverage"]["report"]["fail_under"]
totals = json.load(sys.stdin)["totals"]
failed = False
for label, hit, count in (
    ("Lines", "covered_lines", "num_statements"),
    ("Branches", "covered_branches", "num_branches"),
):
    covered, total = totals[hit], totals[count]
    passed = total > 0 and covered * 100 >= threshold * total
    # Truncate at two decimals so failures never round up to the threshold.
    hundredths = covered * 10000 // total if total else 0
    status = "PASS" if passed else "FAIL"
    print(f"{status} {label} {covered}/{total} ({hundredths / 100:.2f}%), minimum {threshold}%")
    failed |= not passed
sys.exit(int(failed))
