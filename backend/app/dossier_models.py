"""One case-local working set. Material text stays in the confirmed copies."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import backref, relationship

from .database import Base


class CaseDossier(Base):
    __tablename__ = "case_dossiers"
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(String(32), nullable=False)
    snapshot = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False)
    payload = Column(Text, nullable=False)
    checksum = Column(String(64), nullable=False)
    case = relationship(
        "Case", backref=backref("dossier", uselist=False, cascade="all, delete-orphan")
    )
