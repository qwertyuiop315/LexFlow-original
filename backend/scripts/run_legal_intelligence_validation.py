from __future__ import annotations

import argparse
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.legal_intelligence_validation import (  # noqa: E402
    LegalIntelligenceValidationRunner,
    render_markdown,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the offline LexFlow legal intelligence validation suite."
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = LegalIntelligenceValidationRunner().run()
    markdown = render_markdown(report)
    if args.output:
        args.output.write_text(markdown, encoding="utf-8")
        print(f"validation_report={args.output}")
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
