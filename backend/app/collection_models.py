"""Versioned issue selections. The case owns all saved versions, including stale ones."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import backref, relationship

from .clock import utc_now
from .database import Base


class CounselIssueSet(Base):
    __tablename__ = "counsel_issue_sets"
    __table_args__ = (
        UniqueConstraint("case_id", "issue_id", "previous", name="uq_counsel_set_parent"),
    )
    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Issues may be replaced during re-analysis. Never let a replacement erase the old set.
    issue_id = Column(Integer, nullable=False)
    previous = Column(Integer, nullable=False)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    case = relationship("Case", backref=backref("counsel_issue_sets", cascade="all, delete-orphan"))
