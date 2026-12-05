from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Verdict(StrEnum):
    BLOCK = "BLOCK"
    VERIFY = "VERIFY"
    PREMISE_CHANGED = "PREMISE_CHANGED"
    CLEAR = "CLEAR"
    SILENT = "SILENT"


class Operator(StrEnum):
    EQ = "eq"
    NE = "ne"
    LT = "lt"
    LTE = "lte"
    GT = "gt"
    GTE = "gte"


class Scope(BaseModel):
    organization: str = "nexus"
    team: str | None = None
    project: str | None = None
    service: str | None = None
    environment: str | None = None
    resource: str | None = None

    def specificity(self) -> int:
        return sum(value is not None for value in self.model_dump(exclude={"organization"}).values())

    def compatible_with(self, other: "Scope") -> bool:
        if self.organization != other.organization:
            return False
        return all(a is None or b is None or a == b for a, b in zip(
            (self.team, self.project, self.service, self.environment, self.resource),
            (other.team, other.project, other.service, other.environment, other.resource),
        ))


class Citation(BaseModel):
    document_id: str
    title: str
    locator: str
    quote: str
    department: str | None = None


class TypedPremise(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_.]+$")
    operator: Operator = Operator.EQ
    value: float | int | str | bool
    unit: str | None = None
    scope: Scope
    evidence: Citation | None = None


class Ownership(BaseModel):
    organization_id: str = "legacy-demo"
    department_id: str | None = None
    owner_user_id: str | None = None


class PremiseRevision(TypedPremise, Ownership):
    id: str = Field(default_factory=lambda: f"prem_{uuid4().hex[:12]}")
    valid_from: datetime
    valid_to: datetime | None = None
    known_at: datetime = Field(default_factory=now_utc)
    supersedes_id: str | None = None
    is_registry_key: bool = True


class DocumentedRequirement(BaseModel):
    applicable_activity: str
    consideration: str
    citation: Citation


class DocumentRecord(Ownership):
    id: str = Field(default_factory=lambda: f"doc_{uuid4().hex[:12]}")
    title: str
    team: str
    project: str
    doc_type: str = "text"
    content: str
    doc_date: datetime
    uploaded_at: datetime = Field(default_factory=now_utc)
    access_roles: list[str] = Field(default_factory=lambda: ["member"])
    service: str | None = None
    environment: str | None = None
    resource: str | None = None
    content_hash: str | None = None
    analysis: dict[str, Any] | None = None
    extraction_version: str | None = None
    share_with_provider: bool = False
    visibility: Literal["PRIVATE", "DEPARTMENT", "ORGANIZATION"] = "PRIVATE"
    source_type: Literal["manual", "google_drive", "google_docs", "gmail", "google_calendar"] = "manual"
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime | None = None
    documented_requirements: list[DocumentedRequirement] = Field(default_factory=list)


class Experience(Ownership):
    id: str = Field(default_factory=lambda: f"exp_{uuid4().hex[:12]}")
    project: str
    service: str
    event_date: datetime | None
    known_at: datetime
    problem: str | None
    root_cause: str | None
    failed_action: str | None
    outcome: str | None
    environment: str | None = None
    premise_keys: list[str]
    citations: list[Citation]
    trigger: str | None = None
    operating_context: str | None = None
    failure_mechanism: str | None = None
    solution_mechanism: str | None = None
    successful_action: str | None = None
    preconditions: list[str] = Field(default_factory=list)


class Dependency(BaseModel):
    source_key: str
    target_id: str
    target_kind: Literal["decision", "alternative", "experience"]
    description: str
    citation: Citation


class RejectedAlternative(Ownership):
    id: str
    project: str
    title: str
    blocker_key: str
    blocker_operator: Operator
    blocker_value: float | int | str | bool
    scope: Scope
    citation: Citation
    estimated_cost: float | None = None


class DraftPremises(BaseModel):
    replica_count: int | None = Field(default=None, ge=1)
    connections_per_replica: int | None = Field(default=None, ge=1)
    request_rate: float | None = Field(default=None, ge=0)
    rate_limit: float | None = Field(default=None, ge=0)
    monthly_cost: float | None = Field(default=None, ge=0)
    budget_cap: float | None = Field(default=None, ge=0)


class EvaluateRequest(BaseModel):
    project: str
    service: str
    environment: str = "production"
    resource: str | None = None
    text: str = Field(min_length=10)
    premises: DraftPremises = Field(default_factory=DraftPremises)
    as_of: AwareDatetime | None = None


class RuleCheck(BaseModel):
    family: Literal["connections", "rate_limit", "budget"]
    expression: str
    observed: str
    threshold: str | None = None
    passed: bool | None = None


class Question(BaseModel):
    premise_key: str
    prompt: str
    expected_unit: str | None = None


class Evaluation(Ownership):
    id: str = Field(default_factory=lambda: f"eval_{uuid4().hex[:12]}")
    request: EvaluateRequest
    verdict: Verdict
    summary: str
    checks: list[RuleCheck] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    matched_experience_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=now_utc)
    answered_revision_id: str | None = None
    owner: str = "legacy"
    draft_answers: dict[str, PremiseRevision] = Field(default_factory=dict)
    answer_provenance: Literal["user_assertion", "verified_document"] | None = None
    mode: Literal["deterministic", "llm_assisted"] = "deterministic"
    proposed_actions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    advisory: str | None = None
    advisory_question: str | None = None
    retrieval: str | None = None
    intelligence: list[IntelligenceItem] = Field(default_factory=list)


class PremiseAnswer(BaseModel):
    key: str
    value: float | int | str | bool
    unit: str | None = None
    effective_at: AwareDatetime = Field(default_factory=now_utc)
    evidence: Citation | None = None


class IngestRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    team: str = Field(min_length=1, max_length=120)
    project: str = Field(min_length=1, max_length=120)
    doc_date: AwareDatetime
    content: str = Field(min_length=10)
    doc_type: str = "text"
    service: str | None = Field(default=None, min_length=1)
    environment: str | None = Field(default=None, min_length=1)
    resource: str | None = Field(default=None, min_length=1)
    access_roles: list[str] = Field(default_factory=lambda: ["member"])
    share_with_provider: bool = False
    visibility: Literal["PRIVATE", "DEPARTMENT", "ORGANIZATION"] = "PRIVATE"


class IntelligenceItem(Ownership):
    id: str = Field(default_factory=lambda: f"intel_{uuid4().hex[:12]}")
    mechanism: Literal["ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"]
    verdict: Verdict | None = None  # Legacy persisted alerts
    title: str
    detail: str
    citations: list[Citation]
    affected_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=now_utc)
    severity: Literal["review", "warning"] = "review"
    source_department: str | None = None
    target_department: str | None = None
    premise_changes: list[str] = Field(default_factory=list)
    applicability: list[str] = Field(default_factory=list)
    recommendation: str | None = None
    dependency_paths: list[list[str]] = Field(default_factory=list)
    fingerprint: str | None = None
    retrieval: str | None = None
    personal: bool = False
    trigger_document_id: str | None = None
    trigger_excerpt: str | None = None
    prediction_model: str | None = None


class FeedbackRecord(BaseModel):
    id: str
    organization_id: str
    author: str
    alert_id: str
    kind: Literal["useful", "irrelevant", "incorrect_evidence", "premise_correction",
                  "missing_experience", "corrected_explanation"]
    original_prediction: IntelligenceItem
    correction: dict[str, Any]
    evidence: list[Citation] = Field(default_factory=list)
    model_versions: dict[str, str | None] = Field(default_factory=dict)
    submitted_at: datetime = Field(default_factory=now_utc)
    status: Literal["pending", "approved", "rejected"] = "pending"
    reviewer: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None


class IngestResponse(BaseModel):
    document: DocumentRecord
    extracted_premises: list[PremiseRevision]
    intelligence: list[IntelligenceItem]
    flagged_new_registry_keys: list[str]
    mode: Literal["deterministic", "llm", "llm_cached"] = "deterministic"


class AskRequest(BaseModel):
    project: str | None = None
    role: str = "member"
    environment: str | None = None
    resource: str | None = None
    as_of: AwareDatetime | None = None
    previous_question: str | None = Field(default=None, max_length=1000)
    previous_questions: list[str] = Field(default_factory=list, max_length=3)
    question: str = Field(min_length=3, max_length=1000)


class AnswerClaim(BaseModel):
    text: str
    citations: list[Citation]


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    follow_ups: list[str]
    abstained: bool = False
    claims: list[AnswerClaim] = Field(default_factory=list)
    mode: Literal["deterministic", "llm"] = "deterministic"
    retrieval: str = "local_hash"


class ReplayCase(BaseModel):
    id: str
    known_at: datetime
    request: EvaluateRequest


class ReplayMetrics(BaseModel):
    total: int
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    precision: float | None
    recall: float | None
    false_alarm_rate: float | None
    evaluated_at: datetime = Field(default_factory=now_utc)
    cases: list[dict[str, Any]]
    f1: float | None = None
    verdict_accuracy: float | None = None
    per_mechanism: dict[str, dict[str, int | float | None]] = Field(default_factory=dict)
    median_latency_ms: float | None = None
    warning_lead_time_seconds: float | None = None

