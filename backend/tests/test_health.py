from app import main


def test_health_reports_non_sensitive_release_metadata(monkeypatch) -> None:
    monkeypatch.setenv("RENDER_GIT_COMMIT", "cb6769f10fc8f5411dcecfc3e87ed6962ae6e53c")

    payload = main.health()

    assert payload == {
        "status": "ok",
        "service": "LexFlow MVP",
        "release": "cb6769f10fc8",
        "database_revision_required": main.EXPECTED_ALEMBIC_REVISION,
    }
