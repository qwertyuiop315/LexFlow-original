"""Do not reuse a deleted case number for another SQLite case."""

import hashlib
import json
import os

import sqlalchemy as sa
from cryptography.fernet import Fernet, InvalidToken

from alembic import op

revision = "0030_case_ids"
down_revision = "0029_firm"
branch_labels = None
depends_on = None


def _reserved_id(db):
    # Old workspaces can outlive their case. Team references are indexed in
    # firm_rooms. Only admin can bind a case in an encrypted personal vault.
    high = db.scalar(sa.text("SELECT coalesce(max(case_id), 0) FROM firm_rooms"))
    admin = hashlib.sha256(b"member:admin").hexdigest()
    rows = db.execute(
        sa.text(
            "SELECT id, revision, payload FROM studio_vaults WHERE id=:admin OR substr(payload,1,1)='{'"
        ),
        {"admin": admin},
    )
    for key, rev, payload in rows:
        if key == admin:
            try:
                plain = (
                    Fernet(os.environ["LEXFLOW_FIRM_KEY"].strip().encode())
                    .decrypt(payload.encode())
                    .decode()
                )
            except (KeyError, ValueError, InvalidToken):
                raise RuntimeError("迁移前请配置此律所原有的 LEXFLOW_FIRM_KEY。") from None
            prefix, payload = plain.split("\n", 1)
            if prefix != f"{key}:{rev}":
                raise RuntimeError("管理员资料库校验失败")
        for space in json.loads(payload)["spaces"].values():
            high = max(high, space.get("case_id") or 0)
    return high


def _rebuild(enabled):
    with op.batch_alter_table(
        "cases", recreate="always", table_kwargs={"sqlite_autoincrement": enabled}
    ):
        pass


def upgrade():
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        return
    high = _reserved_id(db)
    _rebuild(True)
    if high:
        db.execute(
            sa.text(
                "INSERT INTO sqlite_sequence(name,seq) SELECT 'cases',0 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='cases')"
            )
        )
        db.execute(
            sa.text("UPDATE sqlite_sequence SET seq=max(seq,:high) WHERE name='cases'"),
            {"high": high},
        )


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        _rebuild(False)
