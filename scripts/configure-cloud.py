"""Create deployment secrets once; never print them or replace existing ones."""
import argparse
import base64
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit


def configure(origin: str, target: Path):
    if any(ord(character) < 33 for character in origin):
        raise ValueError("Origin cannot contain whitespace or control characters.")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise ValueError("Use an origin such as https://lexflow.example.com (no path).")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Public deployments require HTTPS; HTTP is only permitted on loopback for testing.")
    values = {
        "PUBLIC_ORIGIN": origin,
        "POSTGRES_PASSWORD": secrets.token_hex(24),
        "LEXFLOW_ACCESS_TOKEN": secrets.token_urlsafe(32),
        "ADMIN_SETTINGS_TOKEN": secrets.token_urlsafe(32),
        "API_KEY_ENCRYPTION_SECRET": base64.urlsafe_b64encode(os.urandom(32)).decode(),
        "LLM_PROVIDER": "glm",
        "LEGAL_RESEARCH_PROVIDER": "disabled",
        "CASE_RETRIEVAL_PROVIDER": "disabled",
    }
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
        output.write("# Private deployment configuration. Back up securely; never put in release bundles.\n")
        output.writelines(f"{key}={value}\n" for key, value in values.items())
    print(f"Created {target.name}. Secrets were not printed. Distribute only the workspace access token to colleagues.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / ".env")
    arguments = parser.parse_args()
    try:
        configure(arguments.origin.rstrip("/"), arguments.output)
    except (ValueError, FileExistsError) as error:
        parser.exit(1, f"Configuration not changed: {error}\n")
