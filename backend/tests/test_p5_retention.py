"""History custody tests against disposable, isolated SQLite databases."""

import json
from contextlib import closing
from hashlib import sha256

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.services.cases import lifecycle
from app.services.evidence_cards import digest

ORIGINAL = b"# P5 retained bytes sentinel\n" * 311
CONTENT = sha256(ORIGINAL).hexdigest()


def report(case, artifact):
    return {
        "case_id": case,
        "index_id": f"{case:032x}",
        "revision": 3,
        "retained": True,
        "anchor": {"digest": CONTENT, "path": "main.py"},
        "sources": [{"path": "main.py", "digest": CONTENT}, {"path": "copy.py", "digest": CONTENT}],
        "title": "历史快照" + str(artifact),
    }


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path / "isolated"))
    engine = create_engine("sqlite:///" + (tmp_path / "catalog.db").as_posix())

    @event.listens_for(engine, "connect")
    def enable_fk(connection, _):
        with closing(connection.cursor()) as cursor:
            cursor.execute("PRAGMA foreign_keys=ON")

    models.Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            for case in (1, 2):
                db.add(models.Case(id=case, title=f"案例{case}", claimant="甲", employer="乙"))
            db.flush()
            for case, artifact in [(1, 7), (1, 8), (2, 9)]:
                value = report(case, artifact)
                db.add(
                    models.EvidenceArtifact(
                        id=artifact,
                        case_id=case,
                        engine="repository-history-v1",
                        source_type="case_material",
                        artifact_type="comparison",
                        payload=json.dumps({"repository_history": value}),
                        storage_policy="local_case_store",
                        source_sha256=CONTENT,
                        derived_sha256=digest(value),
                    )
                )
                db.flush()
                db.add(
                    models.RepositoryHistorySource(
                        artifact_id=artifact, digest=CONTENT, data=ORIGINAL
                    )
                )
            db.commit()
            yield db
    finally:
        engine.dispose()


def test_digest_pk_is_scoped_to_one_artifact(session):
    assert session.query(models.RepositoryHistorySource).count() == 3
    session.add(models.RepositoryHistorySource(artifact_id=7, digest=CONTENT, data=ORIGINAL))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    assert session.get(models.RepositoryHistorySource, (9, CONTENT)).data == ORIGINAL


def test_cascade_deleting_one_artifact_never_removes_shared_digest_in_other_records(session):
    session.query(models.EvidenceArtifact).filter_by(id=7).delete()
    session.commit()
    assert session.get(models.RepositoryHistorySource, (7, CONTENT)) is None
    assert session.get(models.RepositoryHistorySource, (8, CONTENT)).data == ORIGINAL
    assert session.get(models.RepositoryHistorySource, (9, CONTENT)).data == ORIGINAL


def test_recycle_restore_and_permanent_deletion_across_cases(session):
    case = session.get(models.Case, 1)
    lifecycle.archive_case(session, case)
    assert session.get(models.RepositoryHistorySource, (7, CONTENT)).data == ORIGINAL
    lifecycle.restore_case(session, case)
    assert session.get(models.RepositoryHistorySource, (8, CONTENT)).data == ORIGINAL
    lifecycle.archive_case(session, case)
    lifecycle.permanently_delete_case(session, case, case.title)
    assert not session.query(models.EvidenceArtifact).filter_by(case_id=1).count()
    assert [r.artifact_id for r in session.query(models.RepositoryHistorySource)] == [9]
    assert session.get(models.RepositoryHistorySource, (9, CONTENT)).data == ORIGINAL
