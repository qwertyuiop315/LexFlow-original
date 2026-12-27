import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from documents import analyze, canonical

    sys.stdout.buffer.write(
        canonical(analyze(Path(sys.argv[1]).read_bytes(), sys.argv[2]))
    )
