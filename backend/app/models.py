from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from .clock import utc_now
from .database import Base


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    claimant = Column(String(120), nullable=False)
    employer = Column(String(120), nullable=False)
    status = Column(String(50), default="created")
    summary = Column(Text, default="")
    # Keeps the user's original intake text separate from the AI-maintained summary.
    raw_facts = Column(Text, default="")
    claims = Column(Text, nullable=False, default="", server_default="")
    defenses = Column(Text, nullable=False, default="", server_default="")
    procedural_posture = Column(String(255), nullable=False, default="", server_default="")
    claim_amount = Column(String(80), default="")
    case_no = Column(String(80), default="")
    case_type = Column(String(80), default="劳动仲裁")
    stage = Column(String(80), default="材料收集")
    handler = Column(String(120), default="")
    next_follow_up_at = Column(String(32), default="")
    next_action = Column(Text, default="")
    workflow_mode = Column(String(40), default="standard")
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    material_digest = Column(String(64), nullable=True)
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    analysis_version = Column(Integer, nullable=False, default=0, server_default="0")
    report_version = Column(Integer, nullable=False, default=0, server_default="0")
    report_digest = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    deleted_at = Column(DateTime, nullable=True, index=True)
    deleted_from_status = Column(String(50), nullable=True)

    documents = relationship("Document", back_populates="case", cascade="all, delete-orphan")
    evidences = relationship("Evidence", back_populates="case", cascade="all, delete-orphan")
    outputs = relationship("AIOutput", back_populates="case", cascade="all, delete-orphan")
    research_decisions = relationship("ResearchDecision", cascade="all, delete-orphan")
    counsel_drafts = relationship("CounselDraft", cascade="all, delete-orphan")
    counsel_holds = relationship("CounselHold", cascade="all, delete-orphan")
    counsel_releases = relationship("CounselRelease", cascade="all, delete-orphan")
    counsel_release_events = relationship("CounselReleaseEvent", cascade="all, delete-orphan")
    traces = relationship("DecisionTrace", back_populates="case", cascade="all, delete-orphan")
    events = relationship("WorkflowEvent", back_populates="case", cascade="all, delete-orphan")
    work_records = relationship(
        "CaseWorkRecord", back_populates="case", cascade="all, delete-orphan"
    )
    todos = relationship("CaseTodo", back_populates="case", cascade="all, delete-orphan")
    follow_ups = relationship("CaseFollowUp", back_populates="case", cascade="all, delete-orphan")
    reading_runs = relationship("ReadingRun", cascade="all, delete-orphan")
    work_units = relationship("WorkUnit", back_populates="case", cascade="all, delete-orphan")
    facts = relationship("CaseFact", back_populates="case", cascade="all, delete-orphan")
    issues = relationship("CaseIssue", back_populates="case", cascade="all, delete-orphan")
    redactions = relationship(
        "RedactionRecord", back_populates="case", cascade="all, delete-orphan"
    )
    legal_research_runs = relationship(
        "LegalResearchRun", back_populates="case", cascade="all, delete-orphan"
    )
    legal_sources = relationship(
        "LegalSourceRecord", back_populates="case", cascade="all, delete-orphan"
    )
    case_retrieval_runs = relationship(
        "CaseRetrievalRun", back_populates="case", cascade="all, delete-orphan"
    )
    judicial_case_records = relationship(
        "JudicialCaseRecord", back_populates="case", cascade="all, delete-orphan"
    )
    issue_case_citations = relationship(
        "IssueCaseCitation", back_populates="case", cascade="all, delete-orphan"
    )
    case_search_queries = relationship(
        "CaseSearchQuery", back_populates="case", cascade="all, delete-orphan"
    )
    # Prompt 09 unified evidence artifacts. No cascade: artifacts are soft-deleted
    # and may outlive/decouple from a case, so existing deletion behavior is untouched.
    evidence_artifacts = relationship("EvidenceArtifact", back_populates="case")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    file_type = Column(String(40), nullable=False)
    raw_text = Column(Text, default="")
    parsed_json = Column(Text, default="{}")
    uploaded_at = Column(DateTime, default=utc_now)
    original_filename = Column(String(255), nullable=False, default="", server_default="")
    mime_type = Column(
        String(150),
        nullable=False,
        default="application/octet-stream",
        server_default="application/octet-stream",
    )
    file_size = Column(BigInteger, nullable=True)
    checksum = Column(String(64), nullable=True, index=True)
    storage_provider = Column(
        String(40), nullable=False, default="legacy_local", server_default="legacy_local"
    )
    storage_key = Column(String(512), nullable=True)
    # uploaded/parsing/parsed/analyzing/ready/parse_failed/analysis_failed/upload_failed
    processing_status = Column(
        String(40), nullable=False, default="uploaded", server_default="uploaded", index=True
    )
    extraction_error = Column(Text, nullable=False, default="", server_default="")
    updated_at = Column(
        DateTime,
        nullable=True,
        default=utc_now,
        onupdate=utc_now,
    )

    case = relationship("Case", back_populates="documents")
    fact_sources = relationship(
        "FactSource",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    redactions = relationship(
        "RedactionRecord", back_populates="document", cascade="all, delete-orphan"
    )


class Evidence(Base):
    __tablename__ = "evidences"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    name = Column(String(255), nullable=False)
    category = Column(String(80), nullable=False)
    fact_to_prove = Column(Text, nullable=False)
    source_document = Column(String(255), default="")
    strength = Column(String(40), default="medium")
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="evidences")


class AIOutput(Base):
    __tablename__ = "ai_outputs"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    output_type = Column(String(50), nullable=False)
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    meta_json = Column(Text, default="{}")
    work_unit_id = Column(Integer, ForeignKey("work_units.id"), nullable=True)
    review_status = Column(String(40), default="待复核")
    version = Column(Integer, default=1)
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    analysis_version = Column(Integer, nullable=False, default=0, server_default="0")
    report_version = Column(Integer, nullable=False, default=0, server_default="0")
    input_snapshot_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="outputs")


class DecisionTrace(Base):
    __tablename__ = "decision_traces"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    ai_output_id = Column(Integer, ForeignKey("ai_outputs.id"), nullable=True)
    ai_suggestion = Column(Text, nullable=False)
    human_revision = Column(Text, nullable=False)
    revision_reason = Column(Text, nullable=False)
    tags = Column(String(255), default="")
    work_unit_id = Column(Integer, ForeignKey("work_units.id"), nullable=True)
    action = Column(String(80), default="人工修改")
    object_type = Column(String(80), default="AI输出")
    object_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="traces")


class LegalMemory(Base):
    __tablename__ = "legal_memories"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    scenario = Column(Text, nullable=False)
    legal_issue = Column(String(255), nullable=False)
    rule_summary = Column(Text, nullable=False)
    decision_pattern = Column(Text, nullable=False)
    tags = Column(String(255), default="")
    source_trace_id = Column(Integer, ForeignKey("decision_traces.id"), nullable=True)
    source_work_unit_id = Column(Integer, ForeignKey("work_units.id"), nullable=True)
    category = Column(String(80), default="案件经验")
    status = Column(String(40), default="已沉淀")
    review_reason = Column(Text, default="")
    created_at = Column(DateTime, default=utc_now)


class WorkUnit(Base):
    __tablename__ = "work_units"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    code = Column(String(80), nullable=False)
    title = Column(String(120), nullable=False)
    sequence = Column(Integer, nullable=False)
    status = Column(String(40), default="待处理")
    description = Column(Text, default="")
    input_json = Column(Text, default="{}")
    output_json = Column(Text, default="{}")
    # Kept as an identifier to avoid a cyclic DDL dependency with ai_outputs.
    ai_output_id = Column(Integer, nullable=True)
    parent_issue_id = Column(Integer, nullable=True)
    version = Column(Integer, default=1)
    reviewer = Column(String(120), default="")
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    case = relationship("Case", back_populates="work_units")
    case_retrieval_runs = relationship("CaseRetrievalRun", back_populates="work_unit")


class CaseFact(Base):
    __tablename__ = "case_facts"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    work_unit_id = Column(Integer, ForeignKey("work_units.id"), nullable=True)
    category = Column(String(80), default="一般事实")
    ai_fact = Column(Text, nullable=False)
    human_fact = Column(Text, default="")
    source_document = Column(String(255), default="")
    status = Column(String(40), default="待确认")
    confidence = Column(String(40), default="中")
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    case = relationship("Case", back_populates="facts")
    sources = relationship(
        "FactSource",
        back_populates="fact",
        cascade="all, delete-orphan",
    )


class FactSource(Base):
    __tablename__ = "fact_sources"

    id = Column(Integer, primary_key=True)
    fact_id = Column(
        Integer, ForeignKey("case_facts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id = Column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_text = Column(Text, nullable=False)
    page_number = Column(Integer, nullable=True)
    paragraph_index = Column(Integer, nullable=True)
    start_offset = Column(Integer, nullable=True)
    end_offset = Column(Integer, nullable=True)
    # support/supplement/conflict
    relation_type = Column(String(40), nullable=False, default="support", server_default="support")
    created_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    fact = relationship("CaseFact", back_populates="sources")
    document = relationship("Document", back_populates="fact_sources")


class RedactionRecord(Base):
    __tablename__ = "redaction_records"
    __table_args__ = (
        Index("ix_redaction_records_case_status", "case_id", "status"),
        Index(
            "ix_redaction_records_case_source_material_version",
            "case_id",
            "source_material_version",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id = Column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_checksum = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    # detected / draft / confirmed / cancelled / superseded
    status = Column(String(40), nullable=False, default="detected", server_default="detected")
    redacted_text = Column(Text, nullable=False, default="", server_default="")
    # MVP2 permits only redacted confirmed versions across the external LLM boundary.
    analysis_mode = Column(
        String(20), nullable=False, default="redacted", server_default="redacted"
    )
    # REGEX_ONLY is explicit: no unreviewed source text is sent to an external
    # model merely to improve redaction detection.
    detection_mode = Column(
        String(40), nullable=False, default="REGEX_ONLY", server_default="REGEX_ONLY"
    )
    policy = Column(String(40), nullable=False, default="BALANCED", server_default="BALANCED")
    error_code = Column(String(80), nullable=True)
    error_message = Column(String(500), nullable=True)
    source_material_version = Column(Integer, nullable=False, default=0, server_default="0")
    confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    case = relationship("Case", back_populates="redactions")
    document = relationship("Document", back_populates="redactions")
    items = relationship("RedactionItem", back_populates="redaction", cascade="all, delete-orphan")


class RedactionItem(Base):
    __tablename__ = "redaction_items"
    __table_args__ = (
        CheckConstraint("start_offset >= 0", name="ck_redaction_items_start_offset_nonnegative"),
        CheckConstraint("end_offset > start_offset", name="ck_redaction_items_valid_offsets"),
        Index("ix_redaction_items_redaction_risk", "redaction_id", "risk_level"),
    )

    id = Column(Integer, primary_key=True, index=True)
    redaction_id = Column(
        Integer, ForeignKey("redaction_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_type = Column(String(80), nullable=False)
    # Case-scoped opaque identifier.  It is derived from the original value
    # for automatic matches and may be merged by a reviewer; the plaintext is
    # never stored here.
    canonical_entity_id = Column(String(64), nullable=True, index=True)
    risk_level = Column(String(20), nullable=False, default="MEDIUM", server_default="MEDIUM")
    detection_method = Column(String(20), nullable=False, default="USER", server_default="USER")
    requires_confirmation = Column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    start_offset = Column(Integer, nullable=False)
    end_offset = Column(Integer, nullable=False)
    replacement = Column(String(255), nullable=False, default="", server_default="")
    # consistent_alias / partial_mask / full_replace / keep
    action = Column(
        String(40), nullable=False, default="full_replace", server_default="full_replace"
    )
    confidence = Column(Float, nullable=False, default=1.0, server_default="1.0")
    rule_code = Column(String(80), nullable=False, default="manual", server_default="manual")
    # 待确认 / 已接受 / 已保留 / 已驳回 / 人工新增
    review_status = Column(String(40), nullable=False, default="待确认", server_default="待确认")
    # A one-way SHA-256 fingerprint. The original sensitive value is never duplicated here.
    original_fingerprint = Column(String(64), nullable=False)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    redaction = relationship("RedactionRecord", back_populates="items")


class CaseIssue(Base):
    __tablename__ = "case_issues"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    work_unit_id = Column(Integer, ForeignKey("work_units.id"), nullable=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, default="")
    analysis_hint = Column(Text, default="")
    issue_type = Column(
        String(80), nullable=False, default="一般法律争点", server_default="一般法律争点"
    )
    elements_json = Column(Text, nullable=False, default="[]", server_default="[]")
    burden_of_proof_json = Column(Text, nullable=False, default="[]", server_default="[]")
    source = Column(String(40), default="AI建议")
    status = Column(String(40), default="AI建议")
    importance = Column(String(40), default="中")
    related_facts = Column(Text, default="[]")
    # JSON array of CaseFact IDs. related_facts is retained for historical records.
    related_fact_ids = Column(Text, default="[]")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    case = relationship("Case", back_populates="issues")
    case_search_queries = relationship("CaseSearchQuery", back_populates="issue")
    issue_case_citations = relationship("IssueCaseCitation", back_populates="issue")


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    event_type = Column(String(80), nullable=False)
    message = Column(Text, nullable=False)
    payload_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="events")


class LegalResearchRun(Base):
    __tablename__ = "legal_research_runs"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "generation_version", name="uq_legal_research_runs_case_generation"
        ),
        UniqueConstraint(
            "case_id", "published_version", name="uq_legal_research_runs_case_published"
        ),
        CheckConstraint(
            "generation_version >= 1", name="ck_legal_research_runs_generation_positive"
        ),
        CheckConstraint(
            "published_version IS NULL OR published_version >= 1",
            name="ck_legal_research_runs_published_positive",
        ),
        CheckConstraint(
            "status IN ('draft','awaiting_review','running','completed','published','failed','stale','cancelled')",
            name="ck_legal_research_runs_status",
        ),
        CheckConstraint(
            "phase IN ('pending','generating_query','awaiting_review','searching','validating','completed','failed','stale')",
            name="ck_legal_research_runs_phase",
        ),
        Index("ix_legal_research_runs_case_status", "case_id", "status"),
        Index("ix_legal_research_runs_case_published_version", "case_id", "published_version"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    work_unit_id = Column(Integer, ForeignKey("work_units.id", ondelete="SET NULL"), nullable=True)
    generation_version = Column(Integer, nullable=False)
    published_version = Column(Integer, nullable=True)
    status = Column(String(32), nullable=False, default="draft", server_default="draft")
    phase = Column(String(32), nullable=False, default="pending", server_default="pending")
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    effective_at = Column(Date, nullable=True)
    input_hash = Column(String(64), nullable=False)
    query_set_digest = Column(String(64), nullable=True)
    stale_reason = Column(String(120), nullable=True)
    error_code = Column(String(100), nullable=True)
    error_message = Column(String(500), nullable=True)
    published_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    case = relationship("Case", back_populates="legal_research_runs")
    queries = relationship("LegalSearchQuery", back_populates="run", cascade="all, delete-orphan")
    support_plans = relationship(
        "LegalSupportPlan", back_populates="run", cascade="all, delete-orphan"
    )
    case_retrieval_runs = relationship("CaseRetrievalRun", back_populates="legal_research_run")


class LegalSupportPlan(Base):
    __tablename__ = "legal_support_plans"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "issue_id", "version", name="uq_legal_support_plans_run_issue_version"
        ),
        CheckConstraint("version >= 1", name="ck_legal_support_plans_version_positive"),
        CheckConstraint(
            "support_requirement IN ('required','contextual','not_required')",
            name="ck_legal_support_plans_requirement",
        ),
        CheckConstraint(
            "review_status IN ('pending','confirmed','modified','stale')",
            name="ck_legal_support_plans_review_status",
        ),
        CheckConstraint(
            "generation_mode IN ('llm','deterministic')",
            name="ck_legal_support_plans_generation_mode",
        ),
        Index("ix_legal_support_plans_case_issue", "case_id", "issue_id"),
        Index("ix_legal_support_plans_run_review", "run_id", "review_status"),
    )

    id = Column(Integer, primary_key=True)
    run_id = Column(
        Integer, ForeignKey("legal_research_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="SET NULL"), nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    support_requirement = Column(String(32), nullable=False)
    reason = Column(Text, nullable=False)
    review_status = Column(String(24), nullable=False, default="pending", server_default="pending")
    review_reason = Column(Text, nullable=True)
    reviewed_by = Column(String(120), nullable=True)
    skill_name = Column(String(120), nullable=False)
    skill_version = Column(String(40), nullable=False)
    prompt_version = Column(String(100), nullable=False)
    generation_mode = Column(String(24), nullable=False, default="llm", server_default="llm")
    input_digest = Column(String(64), nullable=False)
    output_digest = Column(String(64), nullable=False)
    confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    run = relationship("LegalResearchRun", back_populates="support_plans")
    issue = relationship("CaseIssue")
    slots = relationship("LegalSupportSlot", back_populates="plan", cascade="all, delete-orphan")


class LegalSupportSlot(Base):
    __tablename__ = "legal_support_slots"
    __table_args__ = (
        UniqueConstraint("plan_id", "slot_key", name="uq_legal_support_slots_plan_key"),
        CheckConstraint(
            "slot_type IN ('claim_basis','element','exception_defense','procedure','burden_of_proof','remedy','calculation')",
            name="ck_legal_support_slots_type",
        ),
        CheckConstraint("sort_order >= 0", name="ck_legal_support_slots_sort_nonnegative"),
        Index("ix_legal_support_slots_case_issue", "case_id", "issue_id"),
        Index("ix_legal_support_slots_plan_required", "plan_id", "required"),
    )

    id = Column(Integer, primary_key=True)
    plan_id = Column(
        Integer, ForeignKey("legal_support_plans.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="SET NULL"), nullable=True)
    slot_key = Column(String(80), nullable=False)
    slot_type = Column(String(40), nullable=False)
    title = Column(String(255), nullable=False)
    question = Column(Text, nullable=False)
    required = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    suggested_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    rationale = Column(Text, nullable=True)
    waived = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    waiver_reason = Column(Text, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    plan = relationship("LegalSupportPlan", back_populates="slots")
    issue = relationship("CaseIssue")
    queries = relationship("LegalSearchQuery", back_populates="support_slot")


class LegalSearchQuery(Base):
    __tablename__ = "legal_search_queries"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "issue_key", "revision", name="uq_legal_search_queries_run_issue_revision"
        ),
        CheckConstraint("revision >= 1", name="ck_legal_search_queries_revision_positive"),
        CheckConstraint(
            "status IN ('draft','confirmed','executed','stale','failed','cancelled')",
            name="ck_legal_search_queries_status",
        ),
        CheckConstraint(
            "phase IN ('pending','awaiting_review','searching','validating','completed','failed','stale')",
            name="ck_legal_search_queries_phase",
        ),
        Index("ix_legal_search_queries_run_status", "run_id", "status"),
        Index("ix_legal_search_queries_case_issue", "case_id", "issue_id"),
    )

    id = Column(Integer, primary_key=True)
    run_id = Column(
        Integer, ForeignKey("legal_research_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="SET NULL"), nullable=True)
    issue_key = Column(String(80), nullable=False)
    issue_title_snapshot = Column(String(255), nullable=False)
    issue_version = Column(Integer, nullable=False)
    revision = Column(Integer, nullable=False, default=1, server_default="1")
    parent_query_id = Column(
        Integer, ForeignKey("legal_search_queries.id", ondelete="SET NULL"), nullable=True
    )
    support_slot_id = Column(
        Integer, ForeignKey("legal_support_slots.id", ondelete="SET NULL"), nullable=True
    )
    support_slot_key_snapshot = Column(String(80), nullable=True)
    support_slot_title_snapshot = Column(String(255), nullable=True)
    jurisdiction = Column(
        String(40), nullable=False, default="CN_MAINLAND", server_default="CN_MAINLAND"
    )
    case_type = Column(String(120), nullable=False)
    abstract_facts_json = Column(Text, nullable=False, default="[]", server_default="[]")
    key_dates_json = Column(Text, nullable=False, default="[]", server_default="[]")
    necessary_amounts_json = Column(Text, nullable=False, default="[]", server_default="[]")
    legal_relationships_json = Column(Text, nullable=False, default="[]", server_default="[]")
    base_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    llm_suggested_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    confirmed_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    document_types_json = Column(Text, nullable=False, default="[]", server_default="[]")
    effective_at = Column(Date, nullable=True)
    query_hash = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="draft", server_default="draft")
    phase = Column(
        String(32), nullable=False, default="awaiting_review", server_default="awaiting_review"
    )
    ranking_status = Column(String(24), nullable=False, default="not_run", server_default="not_run")
    ranking_prompt_version = Column(String(100), nullable=True)
    ranking_input_digest = Column(String(64), nullable=True)
    ranking_output_digest = Column(String(64), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    executed_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    run = relationship("LegalResearchRun", back_populates="queries")
    support_slot = relationship("LegalSupportSlot", back_populates="queries")
    citations = relationship(
        "IssueLegalCitation", back_populates="query", cascade="all, delete-orphan"
    )


class LegalSourceRecord(Base):
    __tablename__ = "legal_source_records"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "source_identity_hash",
            "content_hash",
            name="uq_legal_source_records_case_identity_content",
        ),
        CheckConstraint(
            "status IN ('effective','amended','repealed','not_yet_effective','unknown')",
            name="ck_legal_source_records_status",
        ),
        CheckConstraint(
            "validation_status IN ('VALID','VALID_WITH_WARNING','INVALID','UNKNOWN')",
            name="ck_legal_source_records_validation_status",
        ),
        CheckConstraint(
            "length(source_identity_hash) > 0", name="ck_legal_source_records_identity_nonempty"
        ),
        CheckConstraint(
            "length(content_hash) > 0", name="ck_legal_source_records_content_hash_nonempty"
        ),
        Index("ix_legal_source_records_case_identity", "case_id", "source_identity_hash"),
        Index("ix_legal_source_records_case_validation", "case_id", "validation_status"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(80), nullable=False)
    provider_record_id = Column(String(180), nullable=False)
    title = Column(String(500), nullable=False)
    document_type = Column(String(60), nullable=False)
    issuing_authority = Column(String(255), nullable=True)
    jurisdiction = Column(String(40), nullable=False)
    article_number = Column(String(120), nullable=True)
    article_text = Column(Text, nullable=True)
    provider_summary = Column(Text, nullable=True)
    promulgation_date = Column(Date, nullable=True)
    effective_date = Column(Date, nullable=True)
    expiry_date = Column(Date, nullable=True)
    status = Column(String(32), nullable=False, default="unknown", server_default="unknown")
    version_label = Column(String(160), nullable=True)
    source_url = Column(String(1000), nullable=True)
    retrieved_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    source_identity_hash = Column(String(64), nullable=False)
    content_hash = Column(String(64), nullable=False)
    raw_response_reference = Column(String(500), nullable=True)
    validation_status = Column(
        String(32), nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    validation_messages_json = Column(Text, nullable=False, default="[]", server_default="[]")
    validated_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    case = relationship("Case", back_populates="legal_sources")
    citations = relationship(
        "IssueLegalCitation", back_populates="source", cascade="all, delete-orphan"
    )


class IssueLegalCitation(Base):
    __tablename__ = "issue_legal_citations"
    __table_args__ = (
        UniqueConstraint(
            "query_id", "source_record_id", name="uq_issue_legal_citations_query_source"
        ),
        CheckConstraint(
            "selection_status IN ('pending','adopted','rejected')",
            name="ck_issue_legal_citations_selection_status",
        ),
        Index("ix_issue_legal_citations_case_issue", "case_id", "issue_id"),
        Index("ix_issue_legal_citations_query_selection", "query_id", "selection_status"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    query_id = Column(
        Integer, ForeignKey("legal_search_queries.id", ondelete="CASCADE"), nullable=False
    )
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="SET NULL"), nullable=True)
    source_record_id = Column(
        Integer, ForeignKey("legal_source_records.id", ondelete="CASCADE"), nullable=False
    )
    selection_status = Column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    decision_reason = Column(String(500), nullable=True)
    warning_acknowledged_at = Column(DateTime, nullable=True)
    citation_label = Column(String(255), nullable=True)
    selected_excerpt = Column(Text, nullable=True)
    source_content_hash_snapshot = Column(String(64), nullable=False)
    validation_status_snapshot = Column(String(32), nullable=False)
    ai_rank = Column(Integer, nullable=True)
    ai_relevance = Column(String(24), nullable=True)
    ai_reasoning = Column(Text, nullable=True)
    ai_support_direction = Column(String(24), nullable=True)
    ai_limitations = Column(Text, nullable=True)
    ai_related_fact_ids_json = Column(Text, nullable=False, default="[]", server_default="[]")
    ai_recommendation_version = Column(Integer, nullable=True)
    ai_recommendation_digest = Column(String(64), nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    query = relationship("LegalSearchQuery", back_populates="citations")
    source = relationship("LegalSourceRecord", back_populates="citations")


class CaseRetrievalRun(Base):
    __tablename__ = "case_retrieval_runs"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "generation_version", name="uq_case_retrieval_runs_case_generation"
        ),
        UniqueConstraint(
            "case_id", "published_version", name="uq_case_retrieval_runs_case_published"
        ),
        CheckConstraint(
            "generation_version >= 1", name="ck_case_retrieval_runs_generation_positive"
        ),
        CheckConstraint(
            "published_version IS NULL OR published_version >= 1",
            name="ck_case_retrieval_runs_published_positive",
        ),
        CheckConstraint(
            "status IN ('draft','awaiting_review','running','completed','published','failed','stale','cancelled')",
            name="ck_case_retrieval_runs_status",
        ),
        CheckConstraint(
            "phase IN ('pending','generating_query','awaiting_review','searching','validating','completed','failed','stale')",
            name="ck_case_retrieval_runs_phase",
        ),
        Index("ix_case_retrieval_runs_case_status", "case_id", "status"),
        Index("ix_case_retrieval_runs_case_published_version", "case_id", "published_version"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    work_unit_id = Column(Integer, ForeignKey("work_units.id", ondelete="SET NULL"), nullable=True)
    generation_version = Column(Integer, nullable=False)
    published_version = Column(Integer, nullable=True)
    status = Column(String(32), nullable=False, default="draft", server_default="draft")
    phase = Column(String(32), nullable=False, default="pending", server_default="pending")
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    redaction_digest = Column(String(64), nullable=True)
    redaction_references_json = Column(Text, nullable=False, default="[]", server_default="[]")
    legal_research_run_id = Column(
        Integer, ForeignKey("legal_research_runs.id", ondelete="SET NULL"), nullable=True
    )
    legal_research_published_version = Column(Integer, nullable=True)
    legal_research_digest = Column(String(64), nullable=True)
    input_hash = Column(String(64), nullable=False)
    query_set_digest = Column(String(64), nullable=True)
    retrieval_digest = Column(String(64), nullable=True)
    stale_reason = Column(String(120), nullable=True)
    error_code = Column(String(100), nullable=True)
    error_message = Column(String(500), nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    published_at = Column(DateTime, nullable=True)

    case = relationship("Case", back_populates="case_retrieval_runs")
    work_unit = relationship("WorkUnit", back_populates="case_retrieval_runs")
    legal_research_run = relationship("LegalResearchRun", back_populates="case_retrieval_runs")
    queries = relationship("CaseSearchQuery", back_populates="run", cascade="all, delete-orphan")


class CaseSearchQuery(Base):
    __tablename__ = "case_search_queries"
    __table_args__ = (
        UniqueConstraint(
            "run_id", "issue_id", "revision", name="uq_case_search_queries_run_issue_revision"
        ),
        CheckConstraint("revision >= 1", name="ck_case_search_queries_revision_positive"),
        CheckConstraint(
            "result_count >= 0", name="ck_case_search_queries_result_count_nonnegative"
        ),
        CheckConstraint(
            "status IN ('draft','confirmed','executed','stale','failed','cancelled')",
            name="ck_case_search_queries_status",
        ),
        CheckConstraint(
            "result_status IN ('pending','results_available','no_results','failed')",
            name="ck_case_search_queries_result_status",
        ),
        Index("ix_case_search_queries_run_status", "run_id", "status"),
        Index("ix_case_search_queries_case_issue", "case_id", "issue_id"),
    )

    id = Column(Integer, primary_key=True)
    run_id = Column(
        Integer, ForeignKey("case_retrieval_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="CASCADE"), nullable=False)
    revision = Column(Integer, nullable=False, default=1, server_default="1")
    parent_query_id = Column(
        Integer, ForeignKey("case_search_queries.id", ondelete="SET NULL"), nullable=True
    )
    jurisdiction = Column(String(80), nullable=True)
    case_type = Column(String(120), nullable=True)
    cause_of_action = Column(String(255), nullable=True)
    abstract_facts_json = Column(Text, nullable=False, default="[]", server_default="[]")
    legal_relationships_json = Column(Text, nullable=False, default="[]", server_default="[]")
    procedural_posture = Column(String(255), nullable=True)
    court_levels_json = Column(Text, nullable=False, default="[]", server_default="[]")
    date_range_json = Column(Text, nullable=False, default="{}", server_default="{}")
    legal_anchor_citation_ids_json = Column(Text, nullable=False, default="[]", server_default="[]")
    base_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    ai_suggested_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    confirmed_terms_json = Column(Text, nullable=False, default="[]", server_default="[]")
    query_hash = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="draft", server_default="draft")
    result_status = Column(String(32), nullable=False, default="pending", server_default="pending")
    result_count = Column(Integer, nullable=False, default=0, server_default="0")
    no_results_confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    run = relationship("CaseRetrievalRun", back_populates="queries")
    case = relationship("Case", back_populates="case_search_queries")
    issue = relationship("CaseIssue", back_populates="case_search_queries")
    parent_query = relationship("CaseSearchQuery", remote_side=[id], back_populates="children")
    children = relationship("CaseSearchQuery", back_populates="parent_query")
    citations = relationship(
        "IssueCaseCitation", back_populates="query", cascade="all, delete-orphan"
    )


class JudicialCaseRecord(Base):
    __tablename__ = "judicial_case_records"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "source_identity_hash",
            "content_hash",
            name="uq_judicial_case_records_case_identity_content",
        ),
        CheckConstraint(
            "content_kind IN ('FULL_TEXT','EXCERPT','SUMMARY_ONLY','UNKNOWN')",
            name="ck_judicial_case_records_content_kind",
        ),
        CheckConstraint(
            "validation_status IN ('VALID','VALID_WITH_WARNING','INVALID','UNKNOWN')",
            name="ck_judicial_case_records_validation_status",
        ),
        CheckConstraint(
            "length(source_identity_hash) > 0", name="ck_judicial_case_records_identity_nonempty"
        ),
        CheckConstraint(
            "length(content_hash) > 0", name="ck_judicial_case_records_content_hash_nonempty"
        ),
        Index("ix_judicial_case_records_case_provider", "case_id", "provider"),
        Index("ix_judicial_case_records_case_validation", "case_id", "validation_status"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(80), nullable=False)
    provider_record_id = Column(String(180), nullable=False)
    case_name = Column(String(500), nullable=True)
    case_number = Column(String(180), nullable=True)
    court_name = Column(String(255), nullable=True)
    court_level = Column(String(80), nullable=True)
    jurisdiction = Column(String(80), nullable=True)
    document_type = Column(String(80), nullable=True)
    cause_of_action = Column(String(255), nullable=True)
    procedure = Column(String(120), nullable=True)
    judgment_date = Column(Date, nullable=True)
    outcome = Column(String(255), nullable=True)
    provider_summary = Column(Text, nullable=True)
    source_excerpt = Column(Text, nullable=True)
    content_kind = Column(String(32), nullable=False, default="UNKNOWN", server_default="UNKNOWN")
    source_url = Column(String(1000), nullable=True)
    validation_status = Column(
        String(32), nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    validation_messages_json = Column(Text, nullable=False, default="[]", server_default="[]")
    source_identity_hash = Column(String(64), nullable=False)
    content_hash = Column(String(64), nullable=False)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    retrieved_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )

    case = relationship("Case", back_populates="judicial_case_records")
    citations = relationship(
        "IssueCaseCitation", back_populates="source", cascade="all, delete-orphan"
    )


class IssueCaseCitation(Base):
    __tablename__ = "issue_case_citations"
    __table_args__ = (
        UniqueConstraint(
            "query_id", "source_record_id", name="uq_issue_case_citations_query_source"
        ),
        CheckConstraint(
            "selection_status IN ('pending','adopted','rejected')",
            name="ck_issue_case_citations_selection_status",
        ),
        CheckConstraint(
            "legal_treatment IN ('supporting','adverse','distinguished','neutral','mixed','unknown')",
            name="ck_issue_case_citations_legal_treatment",
        ),
        CheckConstraint(
            "provider_rank IS NULL OR provider_rank >= 1",
            name="ck_issue_case_citations_provider_rank_positive",
        ),
        Index("ix_issue_case_citations_case_issue", "case_id", "issue_id"),
        Index("ix_issue_case_citations_query_selection", "query_id", "selection_status"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    query_id = Column(
        Integer, ForeignKey("case_search_queries.id", ondelete="CASCADE"), nullable=False
    )
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="CASCADE"), nullable=False)
    source_record_id = Column(
        Integer, ForeignKey("judicial_case_records.id", ondelete="CASCADE"), nullable=False
    )
    provider_rank = Column(Integer, nullable=True)
    ranking_model_version = Column(String(120), nullable=True)
    ranking_features_json = Column(Text, nullable=False, default="{}", server_default="{}")
    ranking_digest = Column(String(64), nullable=True)
    selection_status = Column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    legal_treatment = Column(
        String(32), nullable=False, default="unknown", server_default="unknown"
    )
    decision_reason = Column(String(500), nullable=True)
    selected_excerpt = Column(Text, nullable=True)
    similarity_notes = Column(Text, nullable=True)
    difference_notes = Column(Text, nullable=True)
    applicability_limits = Column(Text, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    case = relationship("Case", back_populates="issue_case_citations")
    query = relationship("CaseSearchQuery", back_populates="citations")
    issue = relationship("CaseIssue", back_populates="issue_case_citations")
    source = relationship("JudicialCaseRecord", back_populates="citations")


class LegalReasoningSnapshot(Base):
    __tablename__ = "legal_reasoning_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "generation_version", name="uq_legal_reasoning_snapshots_case_generation"
        ),
        UniqueConstraint(
            "case_id", "adopted_version", name="uq_legal_reasoning_snapshots_case_adopted"
        ),
        UniqueConstraint("ai_output_id", name="uq_legal_reasoning_snapshots_ai_output"),
        CheckConstraint(
            "generation_version >= 1", name="ck_legal_reasoning_snapshots_generation_positive"
        ),
        CheckConstraint(
            "adopted_version IS NULL OR adopted_version >= 1",
            name="ck_legal_reasoning_snapshots_adopted_positive",
        ),
        CheckConstraint(
            "classification_confidence IS NULL OR (classification_confidence >= 0 AND classification_confidence <= 1)",
            name="ck_legal_reasoning_snapshots_confidence_range",
        ),
        CheckConstraint(
            "status IN ('draft','awaiting_review','adopted','stale','superseded','failed','cancelled')",
            name="ck_legal_reasoning_snapshots_status",
        ),
        CheckConstraint(
            "phase IN ('classifying','claims','elements','issues','awaiting_review','adopted','failed','stale')",
            name="ck_legal_reasoning_snapshots_phase",
        ),
        Index("ix_legal_reasoning_snapshots_case_status", "case_id", "status"),
        Index("ix_legal_reasoning_snapshots_case_adopted", "case_id", "adopted_version"),
        Index("ix_legal_reasoning_snapshots_case_input_hash", "case_id", "input_hash"),
        Index("ix_legal_reasoning_snapshots_work_unit", "work_unit_id"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    work_unit_id = Column(Integer, ForeignKey("work_units.id", ondelete="SET NULL"), nullable=True)
    ai_output_id = Column(Integer, ForeignKey("ai_outputs.id", ondelete="SET NULL"), nullable=True)
    engine_code = Column(String(80), nullable=False)
    framework_code = Column(String(120), nullable=False)
    classification_code = Column(String(120), nullable=False)
    classification_confidence = Column(Float, nullable=True)
    classification_json = Column(Text, nullable=False, default="{}", server_default="{}")
    generation_version = Column(Integer, nullable=False)
    adopted_version = Column(Integer, nullable=True)
    status = Column(String(32), nullable=False, default="draft", server_default="draft")
    phase = Column(String(32), nullable=False, default="classifying", server_default="classifying")
    material_version = Column(Integer, nullable=False, default=0, server_default="0")
    fact_version = Column(Integer, nullable=False, default=0, server_default="0")
    source_issue_version = Column(Integer, nullable=False, default=0, server_default="0")
    material_digest = Column(String(64), nullable=True)
    redaction_digest = Column(String(64), nullable=True)
    redaction_references_json = Column(Text, nullable=False, default="[]", server_default="[]")
    intake_digest = Column(String(64), nullable=False)
    input_hash = Column(String(64), nullable=False)
    output_digest = Column(String(64), nullable=True)
    projection_digest = Column(String(64), nullable=True)
    methodology_version = Column(String(80), nullable=False)
    prompt_version = Column(String(80), nullable=True)
    engine_version = Column(String(80), nullable=False)
    stale_reason = Column(String(255), nullable=True)
    error_code = Column(String(100), nullable=True)
    error_message = Column(String(500), nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    adopted_at = Column(DateTime, nullable=True)

    case = relationship("Case")
    work_unit = relationship("WorkUnit")
    ai_output = relationship("AIOutput")
    claims = relationship("ReasoningClaim", back_populates="snapshot", cascade="all, delete-orphan")
    elements = relationship(
        "ReasoningElement", back_populates="snapshot", cascade="all, delete-orphan"
    )
    fact_links = relationship(
        "ReasoningFactLink", back_populates="snapshot", cascade="all, delete-orphan"
    )
    issue_nodes = relationship(
        "ReasoningIssueNode", back_populates="snapshot", cascade="all, delete-orphan"
    )


class ReasoningClaim(Base):
    __tablename__ = "reasoning_claims"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "claim_key", name="uq_reasoning_claims_snapshot_key"),
        CheckConstraint(
            "claim_type IN ('PAYMENT_OBLIGATION','SPECIFIC_PERFORMANCE','BREACH_DAMAGES','LIQUIDATED_DAMAGES','TERMINATION_FOR_BREACH','RESTITUTION_AFTER_TERMINATION')",
            name="ck_reasoning_claims_claim_type",
        ),
        CheckConstraint("priority IN ('high','medium','low')", name="ck_reasoning_claims_priority"),
        CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_claims_review_status",
        ),
        Index("ix_reasoning_claims_case_snapshot", "case_id", "snapshot_id"),
        Index("ix_reasoning_claims_snapshot_review", "snapshot_id", "review_status"),
        Index("ix_reasoning_claims_case_type", "case_id", "claim_type"),
    )

    id = Column(Integer, primary_key=True)
    snapshot_id = Column(
        Integer, ForeignKey("legal_reasoning_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    claim_key = Column(String(120), nullable=False)
    claimant_role = Column(String(120), nullable=True)
    respondent_role = Column(String(120), nullable=True)
    claim_type = Column(String(80), nullable=False)
    relief_type = Column(String(80), nullable=True)
    requested_relief = Column(Text, nullable=True)
    amount_text = Column(String(120), nullable=True)
    currency = Column(String(12), nullable=True)
    contract_relationship = Column(String(255), nullable=True)
    legal_basis_hypothesis = Column(Text, nullable=True)
    source_intake_field = Column(String(80), nullable=True)
    priority = Column(String(16), nullable=False, default="medium", server_default="medium")
    review_status = Column(String(20), nullable=False, default="pending", server_default="pending")
    human_revision = Column(Text, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    snapshot = relationship("LegalReasoningSnapshot", back_populates="claims")
    case = relationship("Case")
    elements = relationship(
        "ReasoningElement", back_populates="claim", cascade="all, delete-orphan"
    )
    fact_links = relationship(
        "ReasoningFactLink", back_populates="claim", cascade="all, delete-orphan"
    )
    issue_nodes = relationship(
        "ReasoningIssueNode", back_populates="claim", cascade="all, delete-orphan"
    )


class ReasoningElement(Base):
    __tablename__ = "reasoning_elements"
    __table_args__ = (
        UniqueConstraint("claim_id", "element_key", name="uq_reasoning_elements_claim_key"),
        CheckConstraint(
            "element_type IN ('right_creation','right_obstruction','right_extinction','defense','remedy','procedure')",
            name="ck_reasoning_elements_type",
        ),
        CheckConstraint(
            "fact_status IN ('supported','contradicted','disputed','missing','unknown')",
            name="ck_reasoning_elements_fact_status",
        ),
        CheckConstraint(
            "assessment IN ('satisfied','not_satisfied','uncertain','not_applicable')",
            name="ck_reasoning_elements_assessment",
        ),
        CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_elements_review_status",
        ),
        Index("ix_reasoning_elements_snapshot", "snapshot_id"),
        Index("ix_reasoning_elements_claim_sort", "claim_id", "sort_order"),
        Index("ix_reasoning_elements_case_assessment", "case_id", "assessment"),
        Index("ix_reasoning_elements_snapshot_review", "snapshot_id", "review_status"),
    )

    id = Column(Integer, primary_key=True)
    snapshot_id = Column(
        Integer, ForeignKey("legal_reasoning_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    claim_id = Column(
        Integer, ForeignKey("reasoning_claims.id", ondelete="CASCADE"), nullable=False
    )
    element_key = Column(String(120), nullable=False)
    element_type = Column(String(32), nullable=False)
    template_version = Column(String(80), nullable=False)
    name = Column(String(255), nullable=False)
    legal_question = Column(Text, nullable=False)
    burden_party = Column(String(120), nullable=True)
    fact_status = Column(String(20), nullable=False, default="unknown", server_default="unknown")
    assessment = Column(String(24), nullable=False, default="uncertain", server_default="uncertain")
    reasoning = Column(Text, nullable=True)
    evidence_need = Column(Text, nullable=True)
    research_question = Column(Text, nullable=True)
    review_status = Column(String(20), nullable=False, default="pending", server_default="pending")
    human_revision = Column(Text, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    snapshot = relationship("LegalReasoningSnapshot", back_populates="elements")
    case = relationship("Case")
    claim = relationship("ReasoningClaim", back_populates="elements")
    fact_links = relationship(
        "ReasoningFactLink", back_populates="element", cascade="all, delete-orphan"
    )
    issue_nodes = relationship("ReasoningIssueNode", back_populates="element")


class ReasoningFactLink(Base):
    __tablename__ = "reasoning_fact_links"
    __table_args__ = (
        UniqueConstraint(
            "element_id",
            "fact_id",
            "relation_type",
            name="uq_reasoning_fact_links_element_fact_relation",
        ),
        CheckConstraint(
            "relation_type IN ('supports','contradicts','context')",
            name="ck_reasoning_fact_links_relation_type",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_reasoning_fact_links_confidence_range",
        ),
        Index("ix_reasoning_fact_links_snapshot", "snapshot_id"),
        Index("ix_reasoning_fact_links_element", "element_id"),
        Index("ix_reasoning_fact_links_fact", "fact_id"),
        Index("ix_reasoning_fact_links_case_fact_version", "case_id", "fact_version"),
    )

    id = Column(Integer, primary_key=True)
    snapshot_id = Column(
        Integer, ForeignKey("legal_reasoning_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    claim_id = Column(
        Integer, ForeignKey("reasoning_claims.id", ondelete="CASCADE"), nullable=False
    )
    element_id = Column(
        Integer, ForeignKey("reasoning_elements.id", ondelete="CASCADE"), nullable=False
    )
    fact_id = Column(Integer, ForeignKey("case_facts.id", ondelete="SET NULL"), nullable=True)
    fact_version = Column(Integer, nullable=False)
    fact_content_hash = Column(String(64), nullable=False)
    relation_type = Column(String(20), nullable=False)
    confidence = Column(Float, nullable=True)
    rationale = Column(Text, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )

    snapshot = relationship("LegalReasoningSnapshot", back_populates="fact_links")
    case = relationship("Case")
    claim = relationship("ReasoningClaim", back_populates="fact_links")
    element = relationship("ReasoningElement", back_populates="fact_links")
    fact = relationship("CaseFact")


class ReasoningIssueNode(Base):
    __tablename__ = "reasoning_issue_nodes"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "node_key", name="uq_reasoning_issue_nodes_snapshot_key"),
        UniqueConstraint(
            "projected_case_issue_id", name="uq_reasoning_issue_nodes_projected_issue"
        ),
        CheckConstraint(
            "node_type IN ('claim','threshold','element','defense','remedy','procedure')",
            name="ck_reasoning_issue_nodes_type",
        ),
        CheckConstraint(
            "importance IN ('高','中','低')", name="ck_reasoning_issue_nodes_importance"
        ),
        CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_issue_nodes_review_status",
        ),
        Index("ix_reasoning_issue_nodes_snapshot_parent", "snapshot_id", "parent_node_id"),
        Index("ix_reasoning_issue_nodes_case_review", "case_id", "review_status"),
        Index("ix_reasoning_issue_nodes_claim_sort", "claim_id", "sort_order"),
        Index("ix_reasoning_issue_nodes_projected_issue", "projected_case_issue_id"),
    )

    id = Column(Integer, primary_key=True)
    snapshot_id = Column(
        Integer, ForeignKey("legal_reasoning_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    claim_id = Column(
        Integer, ForeignKey("reasoning_claims.id", ondelete="CASCADE"), nullable=False
    )
    element_id = Column(
        Integer, ForeignKey("reasoning_elements.id", ondelete="SET NULL"), nullable=True
    )
    parent_node_id = Column(
        Integer, ForeignKey("reasoning_issue_nodes.id", ondelete="SET NULL"), nullable=True
    )
    node_key = Column(String(120), nullable=False)
    node_type = Column(String(24), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    issue_type = Column(String(80), nullable=False)
    importance = Column(String(8), nullable=False, default="中", server_default="中")
    review_status = Column(String(20), nullable=False, default="pending", server_default="pending")
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    projected_case_issue_id = Column(
        Integer, ForeignKey("case_issues.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    snapshot = relationship("LegalReasoningSnapshot", back_populates="issue_nodes")
    case = relationship("Case")
    claim = relationship("ReasoningClaim", back_populates="issue_nodes")
    element = relationship("ReasoningElement", back_populates="issue_nodes")
    parent = relationship("ReasoningIssueNode", remote_side=[id], back_populates="children")
    children = relationship("ReasoningIssueNode", back_populates="parent")
    projected_case_issue = relationship("CaseIssue")


class SystemSetting(Base):
    """Small database-backed configuration center for runtime-safe settings."""

    __tablename__ = "system_settings"

    key = Column(String(120), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class AIExecutionLog(Base):
    """Prompt-free audit metadata showing where AI participated."""

    __tablename__ = "ai_execution_logs"
    __table_args__ = (
        Index("ix_ai_execution_logs_created_at", "created_at"),
        Index("ix_ai_execution_logs_task_provider", "task_type", "provider"),
    )

    id = Column(Integer, primary_key=True)
    task_type = Column(String(100), nullable=False)
    provider = Column(String(40), nullable=False)
    model = Column(String(160), nullable=False)
    latency_ms = Column(Integer, nullable=False, default=0, server_default="0")
    success = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    prompt_tokens = Column(Integer, nullable=True)
    completion_tokens = Column(Integer, nullable=True)
    prompt_version = Column(String(100), nullable=True)
    error_code = Column(String(100), nullable=True)
    skill_name = Column(String(120), nullable=True)
    skill_version = Column(String(40), nullable=True)
    execution_mode = Column(String(40), nullable=False, default="llm", server_default="llm")
    input_digest = Column(String(64), nullable=True)
    output_digest = Column(String(64), nullable=True)
    review_status = Column(
        String(40), nullable=False, default="pending_review", server_default="pending_review"
    )
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )


class CaseWorkRecord(Base):
    __tablename__ = "case_work_records"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    content = Column(Text, nullable=False)
    record_type = Column(String(80), default="工作记录")
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="work_records")


class CaseTodo(Base):
    __tablename__ = "case_todos"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    title = Column(String(255), nullable=False)
    due_date = Column(String(32), default="")
    priority = Column(String(32), default="普通")
    completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="todos")


class CaseFollowUp(Base):
    __tablename__ = "case_follow_ups"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=False)
    progress = Column(Text, nullable=False)
    next_action = Column(Text, default="")
    follow_up_at = Column(String(32), default="")
    stage = Column(String(80), default="")
    created_at = Column(DateTime, default=utc_now)

    case = relationship("Case", back_populates="follow_ups")


class EvidenceArtifact(Base):
    """Prompt 09 unified evidence artifact — the cross-module closure foundation.

    A single artifact table backs documents, media, detections, comparisons,
    keyframes, OCR and report outputs.  Raw media is never stored here; only
    provenance metadata plus a JSON-encoded engine ``payload`` (provider / mode /
    range / metrics) is retained so the record is safe to share and audit.
    """

    __tablename__ = "evidence_artifacts"
    __table_args__ = (
        CheckConstraint(
            "artifact_type IN ('document','media','detection','comparison','keyframe','ocr','report')",
            name="ck_evidence_artifacts_artifact_type",
        ),
        CheckConstraint(
            "source_type IN ('upload','benchmark','external','case_material')",
            name="ck_evidence_artifacts_source_type",
        ),
        CheckConstraint(
            "storage_policy IN ('browser_only','local_case_store','external_reference')",
            name="ck_evidence_artifacts_storage_policy",
        ),
        CheckConstraint(
            "status IN ('draft','pending_review','confirmed','superseded','invalid')",
            name="ck_evidence_artifacts_status",
        ),
        Index("ix_evidence_artifacts_case_status", "case_id", "status"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id"), nullable=True, index=True)
    artifact_type = Column(String(40), nullable=False)
    title = Column(String(255), nullable=False, default="", server_default="")
    source_type = Column(String(40), nullable=False, default="upload", server_default="upload")
    original_filename = Column(String(255), nullable=True)
    mime_type = Column(String(150), nullable=True)
    size = Column(BigInteger, nullable=True)
    duration = Column(Float, nullable=True)
    dimensions = Column(String(40), nullable=True)
    source_sha256 = Column(String(64), nullable=True, index=True)
    derived_sha256 = Column(String(64), nullable=True)
    storage_policy = Column(
        String(40), nullable=False, default="browser_only", server_default="browser_only"
    )
    confidentiality_level = Column(
        String(40), nullable=False, default="standard", server_default="standard"
    )
    status = Column(
        String(40), nullable=False, default="pending_review", server_default="pending_review"
    )
    model_hash = Column(String(64), nullable=True)
    engine = Column(String(120), nullable=True)
    # JSON-encoded engine response / metrics (provider, mode, range, ...). NOT raw media.
    payload = Column(Text, nullable=True)
    created_by = Column(String(120), nullable=False, default="system", server_default="system")
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    deleted_at = Column(DateTime, nullable=True, index=True)

    case = relationship("Case", back_populates="evidence_artifacts")
    reviews = relationship(
        "EvidenceReview",
        back_populates="artifact",
        cascade="all, delete-orphan",
        order_by="EvidenceReview.id",
    )
    links = relationship(
        "EvidenceLink",
        back_populates="artifact",
        cascade="all, delete-orphan",
        order_by="EvidenceLink.id",
    )


class EvidenceDerivation(Base):
    """Append-only lineage edge: a child artifact derived from a parent artifact."""

    __tablename__ = "evidence_derivations"
    __table_args__ = (
        Index("ix_evidence_derivations_parent_artifact_id", "parent_artifact_id"),
        Index("ix_evidence_derivations_child_artifact_id", "child_artifact_id"),
    )

    id = Column(Integer, primary_key=True)
    parent_artifact_id = Column(Integer, ForeignKey("evidence_artifacts.id"), nullable=False)
    child_artifact_id = Column(Integer, ForeignKey("evidence_artifacts.id"), nullable=False)
    operation = Column(String(80), nullable=False)
    tool_name = Column(String(120), nullable=True)
    tool_version = Column(String(40), nullable=True)
    model_hash = Column(String(64), nullable=True)
    # JSON-encoded parameters snapshot.
    parameters = Column(Text, nullable=True)
    started_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )
    completed_at = Column(DateTime, nullable=True)


class EvidenceReview(Base):
    """Append-only human review decision on an artifact."""

    __tablename__ = "evidence_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('confirmed','rejected','needs_more')",
            name="ck_evidence_reviews_decision",
        ),
        Index("ix_evidence_reviews_artifact_id", "artifact_id"),
    )

    id = Column(Integer, primary_key=True)
    artifact_id = Column(Integer, ForeignKey("evidence_artifacts.id"), nullable=False)
    reviewer = Column(String(120), nullable=False, default="system", server_default="system")
    decision = Column(String(40), nullable=False)
    note = Column(Text, nullable=False, default="", server_default="")
    reviewed_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )

    artifact = relationship("EvidenceArtifact", back_populates="reviews")


class EvidenceLink(Base):
    """Reference from a confirmed artifact to a downstream case object."""

    __tablename__ = "evidence_links"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('fact','issue','legal_source','case_citation','document_section')",
            name="ck_evidence_links_target_type",
        ),
        Index("ix_evidence_links_artifact_id", "artifact_id"),
    )

    id = Column(Integer, primary_key=True)
    artifact_id = Column(Integer, ForeignKey("evidence_artifacts.id"), nullable=False)
    target_type = Column(String(40), nullable=False)
    target_id = Column(String(120), nullable=False)
    relation = Column(String(80), nullable=False, default="supports", server_default="supports")
    created_at = Column(
        DateTime, nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP")
    )

    artifact = relationship("EvidenceArtifact", back_populates="links")


class PocketHandoff(Base):
    """LexFlow 手机端交给电脑的一次移交。

    服务器只经手密文；令牌只存 SHA-256。到期或结束以后，密文清空，只留下令牌指纹。
    """

    __tablename__ = "pocket_handoffs"

    session = Column(String(64), primary_key=True)
    desktop_token_hash = Column(String(64), nullable=False)
    # 下面四列要等手机交来材料才有。
    phone_token_hash = Column(String(64), nullable=True)
    phone_key = Column(String(87), nullable=True)
    nonce = Column(String(16), nullable=True)
    ciphertext = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=False, index=True)


class PocketAdvice(Base):
    """复核人送回手机的一条意见，同样只有密文。编号从小到大就是先后顺序。"""

    __tablename__ = "pocket_advice"

    id = Column(Integer, primary_key=True)
    session = Column(
        String(64),
        ForeignKey("pocket_handoffs.session", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    nonce = Column(String(16), nullable=False)
    ciphertext = Column(Text, nullable=False)


class PocketFile(Base):
    """手机一起交来的原文件，只有密文。切成小段存，编号从小到大接起来就是一整份。"""

    __tablename__ = "pocket_files"
    __table_args__ = (Index("ix_pocket_files_session_material", "session", "material"),)

    id = Column(Integer, primary_key=True)
    session = Column(
        String(64), ForeignKey("pocket_handoffs.session", ondelete="CASCADE"), nullable=False
    )
    material = Column(String(64), nullable=False)
    content = Column(LargeBinary, nullable=False)


class ResearchDecision(Base):
    """Append-only review of one official passage in the context of a specific issue."""

    __tablename__ = "research_decisions"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "issue_id", "source_id", "previous", name="uq_research_previous"
        ),
    )
    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Issue rows can be regenerated. Retain the reviewed context in the snapshot.
    issue_id = Column(Integer, nullable=False)
    source_id = Column(String(160), nullable=False)
    previous = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)


class CounselDraft(Base):
    """Explicit case-local snapshots, kept separate from generic outputs and exports."""

    __tablename__ = "counsel_drafts"

    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id = Column(Integer, nullable=True)
    title = Column(String(80), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)


class CounselHold(Base):
    """A case-local working copy awaiting renewed review."""

    __tablename__ = "counsel_holds"

    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = Column(String(80), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)


class CounselRelease(Base):
    """A record of a generated document, keyed for lookup by the actual DOCX digest."""

    __tablename__ = "counsel_releases"

    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = Column(String(80), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)
    docx_sha256 = Column(String(64), nullable=False, index=True)
    events = relationship("CounselReleaseEvent", cascade="all, delete-orphan")


class CounselReleaseEvent(Base):
    """Manual register. Each entry can have at most one successor in the same release."""

    __tablename__ = "counsel_release_events"
    __table_args__ = (
        UniqueConstraint("release_id", "previous_id", name="uq_counsel_event_predecessor"),
    )

    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    release_id = Column(
        Integer, ForeignKey("counsel_releases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    snapshot = Column(Text, nullable=False)
    sha256 = Column(String(64), nullable=False)


class RepositoryMatchSource(Base):
    """Opt-in file bytes. Never embedded in a generic artifact payload."""

    __tablename__ = "repository_match_sources"
    artifact_id = Column(
        Integer, ForeignKey("evidence_artifacts.id", ondelete="CASCADE"), primary_key=True
    )
    side = Column(String(1), primary_key=True)
    digest = Column(String(64), nullable=False)
    data = Column(LargeBinary, nullable=False)


class RepositoryHistorySource(Base):
    """Optional immutable source bytes, shared only within one history artifact."""

    __tablename__ = "repository_history_sources"
    artifact_id = Column(
        Integer, ForeignKey("evidence_artifacts.id", ondelete="CASCADE"), primary_key=True
    )
    digest = Column(String(64), primary_key=True)
    data = Column(LargeBinary, nullable=False)


class IssueEvidencePosition(Base):
    """A reviewer's explicit position. A change to either input invalidates it."""

    __tablename__ = "issue_evidence_positions"
    issue_id = Column(Integer, ForeignKey("case_issues.id", ondelete="CASCADE"), primary_key=True)
    evidence_id = Column(Integer, ForeignKey("evidences.id", ondelete="CASCADE"), primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    basis = Column(String(64), nullable=False)
    direction = Column(String(16), nullable=False)
    note = Column(Text, nullable=False)


class ReadingRun(Base):
    __tablename__ = "reading_runs"

    id = Column(Integer, primary_key=True)
    case_id = Column(
        Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    unit_id = Column(Integer, nullable=False, index=True)
    active_unit = Column(Integer, unique=True)
    snapshot = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False)
    message = Column(Text, nullable=False, default="")
    plan_json = Column(Text, nullable=False)
    lease_until = Column(DateTime)
    revision = Column(Integer, nullable=False, default=0)
    done = Column(Integer, nullable=False, default=0)
    covered = Column(Integer, nullable=False, default=0)
    calls = Column(Integer, nullable=False, default=0)
    tokens = Column(Integer, nullable=False, default=0)
    max_calls = Column(Integer, nullable=False)
    max_tokens = Column(Integer, nullable=False)
    fallback = Column(Integer, nullable=False, default=0)
    facts = Column(Integer, nullable=False, default=0)
    parts = relationship("ReadingPart", cascade="all, delete-orphan")


class ReadingPart(Base):
    __tablename__ = "reading_parts"
    __table_args__ = (
        UniqueConstraint("run_id", "ordinal", "begin_at", name="uq_reading_interval"),
    )

    id = Column(Integer, primary_key=True)
    run_id = Column(
        Integer, ForeignKey("reading_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordinal = Column(Integer, nullable=False)
    begin_at = Column(Integer, nullable=False)
    end_at = Column(Integer, nullable=False)
    result = Column(Text)


from . import collection_models as collection_models  # noqa: E402
from . import dossier_models as dossier_models  # noqa: E402
from . import improvement_models as improvement_models  # noqa: E402


class StudioVault(Base):
    __tablename__ = "studio_vaults"

    id = Column(String(64), primary_key=True)
    revision = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)


class FirmMember(Base):
    __tablename__ = "firm_members"
    name = Column(String(48), primary_key=True)
    admin = Column(Boolean, nullable=False, default=False)
    active = Column(Boolean, nullable=False, default=True)
    password = Column(Text, nullable=False, default="")
    invite = Column(String(64), nullable=False, default="")
    expires = Column(DateTime)
    failures = Column(Integer, nullable=False, default=0)
    blocked = Column(DateTime)
    generation = Column(Integer, nullable=False, default=1)


class FirmSession(Base):
    __tablename__ = "firm_sessions"
    id = Column(String(64), primary_key=True)
    member = Column(String(48), ForeignKey("firm_members.name"), nullable=False)
    generation = Column(Integer, nullable=False)
    expires = Column(DateTime, nullable=False)


class FirmRoom(Base):
    __tablename__ = "firm_rooms"
    id = Column(String(32), primary_key=True)
    label = Column(String(80), nullable=False)
    case_id = Column(Integer)


class FirmGrant(Base):
    __tablename__ = "firm_grants"
    room = Column(String(32), ForeignKey("firm_rooms.id"), primary_key=True)
    member = Column(String(48), ForeignKey("firm_members.name"), primary_key=True)
    role = Column(String(12), nullable=False)


class FirmAudit(Base):
    __tablename__ = "firm_audit"
    id = Column(Integer, primary_key=True)
    at = Column(DateTime, nullable=False, default=utc_now)
    actor = Column(String(48), nullable=False)
    action = Column(String(40), nullable=False)
    target = Column(String(96), nullable=False)
