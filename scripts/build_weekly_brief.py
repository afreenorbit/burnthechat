"""Build a dated HTML and JSON weekly brief from the latest public release."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


def build(output: Path, fresh: bool = True) -> dict[str, object]:
    output.mkdir(parents=True, exist_ok=True)
    brief = app.weekly_brief(fresh=fresh)
    (output / "weekly-brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "weekly-brief.html").write_text(app.weekly_brief_report(fresh=fresh), encoding="utf-8")
    return {"start": brief["start"], "end": brief["end"], "source_release": brief["built_at"], "output": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("artifacts/weekly-brief"))
    parser.add_argument("--saved", action="store_true", help="Use the checked-in snapshot instead of checking the latest release")
    args = parser.parse_args()
    print(build(args.output, fresh=not args.saved))
