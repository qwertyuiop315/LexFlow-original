"""Case-local opt-in and one categorical label per reviewed fact. No text copy."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import backref, relationship

from .clock import utc_now
from .database import Base


class ImprovementConsent(Base):
    __tablename__ = "improvement_consents"

    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    enabled = Column(Boolean, nullable=False)
    revision = Column(String(32), nullable=False)
    changed_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    case = relationship(
        "Case", backref=backref("improvement_consent", uselist=False, cascade="all, delete-orphan")
    )
    feedback = relationship("FactFeedback", cascade="all, delete-orphan")


class FactFeedback(Base):
    __tablename__ = "fact_feedback"

    case_id = Column(
        Integer, ForeignKey("improvement_consents.case_id", ondelete="CASCADE"), primary_key=True
    )
    fact_id = Column(Integer, ForeignKey("case_facts.id", ondelete="CASCADE"), primary_key=True)
    material_version = Column(Integer, nullable=False)
    fact_version = Column(Integer, nullable=False)
    fact_updated_at = Column(DateTime, nullable=False)
    reason = Column(String(32), nullable=False)
    recorded_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    # Development SQLite databases can have foreign key enforcement disabled.
    fact = relationship(
        "CaseFact", backref=backref("feedback", uselist=False, cascade="all, delete-orphan")
    )
