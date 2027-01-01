"""Execute the bounded component pass in a disposable process. No checkout or extraction."""

import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from software_attribution import analyze

        data = [
            (name, sys.stdin.buffer.read(int(size)))
            for name, size in json.loads(sys.stdin.buffer.readline())
        ]
        previews = {}
        result = {"report": analyze(data, previews=previews), "previews": previews}
    except (ValueError, RecursionError) as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=True))
