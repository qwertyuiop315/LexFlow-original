"""P6 database constraints and case deletion against disposable SQLite workspaces."""

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.services.cases import lifecycle


def record(case):
    return {"case_id": case, "snapshot": "{}", "sha256": "a" * 64}


def entry(case, release, previous):
    return models.CounselReleaseEvent(**record(case), release_id=release, previous_id=previous)


@pytest.fixture(params=[True, False], ids=["foreign-keys", "orm-only"])
def session(tmp_path, monkeypatch, request):
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path / "isolated"))
    engine = create_engine("sqlite:///" + (tmp_path / "test.db").as_posix())

    @event.listens_for(engine, "connect")
    def configure_fk(connection, _):
        connection.execute("PRAGMA foreign_keys=" + ("ON" if request.param else "OFF")).close()

    models.Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            for case in (1, 2):
                db.add(models.Case(id=case, title=f"案例{case}", claimant="甲", employer="乙"))
                db.flush()
                db.add(models.CounselHold(**record(case), title="待核"))
                db.add(
                    models.CounselRelease(
                        **record(case), id=case, title="已生成", docx_sha256="d" * 64
                    )
                )
                db.flush()
                first = entry(case, case, 0)
                db.add(first)
                db.flush()
                db.add(entry(case, case, first.id))
            db.commit()
            yield db
    finally:
        engine.dispose()


def test_recycle_restore_and_delete_keep_other_case_and_same_docx(session):
    case = session.get(models.Case, 1)
    assert len(case.counsel_holds) == len(case.counsel_releases) == 1
    assert len(case.counsel_release_events) == 2
    lifecycle.archive_case(session, case)
    assert all(row.created_at for row in case.counsel_release_events)
    assert case.counsel_holds[0].title == "待核"
    assert case.counsel_releases[0].title == "已生成"
    lifecycle.restore_case(session, case)
    assert len(case.counsel_releases[0].events) == 2
    lifecycle.archive_case(session, case)
    lifecycle.permanently_delete_case(session, case, case.title)
    for model, expected in (
        (models.CounselHold, 1),
        (models.CounselRelease, 1),
        (models.CounselReleaseEvent, 2),
    ):
        assert [row.case_id for row in session.query(model)] == [2] * expected


@pytest.mark.parametrize("first", [True, False])
def test_duplicate_event_predecessors_fail_without_mutating_previous_rows(session, first):
    chain = session.query(models.CounselReleaseEvent).filter_by(release_id=1)
    start = chain.filter_by(previous_id=0).one()
    assert chain.filter_by(previous_id=start.id).one()
    session.add(entry(1, 1, 0 if first else start.id))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    assert chain.count() == 2
    assert session.query(models.CounselReleaseEvent).filter_by(release_id=2).count() == 2


def test_release_cascade_does_not_delete_related_case_or_hold(session):
    session.delete(session.get(models.CounselRelease, 1))
    session.commit()
    assert session.query(models.CounselReleaseEvent).filter_by(release_id=1).count() == 0
    assert session.query(models.CounselReleaseEvent).filter_by(release_id=2).count() == 2
    assert session.query(models.CounselHold).count() == session.query(models.Case).count() == 2
