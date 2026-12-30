"""Universal Scheduling Intermediate Representation (USIR) Pydantic models."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class Activity(BaseModel):
    """Universal work unit (shift, compute task, manufacturing op, delivery stop)."""
    id: str
    name: str
    duration_hours: int = Field(default=8, ge=1, le=24)
    priority: int = Field(default=3, ge=1, le=5)
    required_trust: float = Field(default=0.70, ge=0.0, le=1.0)
    required_mips: int = Field(default=10000, ge=0)
    env: str = "Cloud"
    predecessors: List[str] = Field(default_factory=list)


class Resource(BaseModel):
    """Universal execution resource (worker, compute node, machine, vehicle)."""
    id: str
    name: str
    team_id: str
    mgr_id: str
    role: str
    trust_score: float = Field(default=0.90, ge=0.0, le=1.0)
    mips: int = Field(default=12000, ge=0)
    availability: str = "Available"
    phone: str = ""
    assigned_node: int = 1
    env: str = "Cloud"
    max_shifts_per_week: int = Field(default=5, ge=0, le=7)
    max_hours_per_week: int = Field(default=40, ge=0, le=168)
    unavailable_slots: List[str] = Field(default_factory=list)


class ConstraintRule(BaseModel):
    """Formal constraint extracted from natural language or system policy."""
    rule_id: str
    rule_type: Literal[
        "min_coverage",
        "max_shifts_per_week",
        "max_hours_per_week",
        "min_trust",
        "availability_lock",
        "single_shift_per_day",
    ]
    description: str
    shift_name: Optional[str] = None
    day_index: Optional[int] = None
    target_resource_id: Optional[str] = None
    value: float
    is_hard: bool = True


class USIRModel(BaseModel):
    """Dataset-agnostic scheduling model consumed by OR-Tools CP-SAT."""
    domain: str = "workforce_and_workflow"
    days: List[str] = Field(default_factory=lambda: ["Mon", "Tue", "Wed", "Thu", "Fri"])
    shifts: List[str] = Field(default_factory=lambda: ["Morning", "Evening", "Night"])
    activities: List[Activity] = Field(default_factory=list)
    resources: List[Resource] = Field(default_factory=list)
    constraints: List[ConstraintRule] = Field(default_factory=list)


class ScheduleAssignment(BaseModel):
    """Single verified shift assignment from CP-SAT."""
    resource_id: str
    resource_name: str
    team_id: str
    day: str
    shift: str
    hours: int
    trust_score: float
    confirmation_status: Literal["PENDING_DISPATCH", "SMS_CALL_SENT", "CONFIRMED", "DECLINED"] = "PENDING_DISPATCH"


class ConflictExplanation(BaseModel):
    """Human-readable Minimal Unsatisfiable Core (MUC) diagnostic."""
    rule_id: str
    description: str
    suggestion: str


class SolverResult(BaseModel):
    """Deterministic CP-SAT execution output."""
    status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "BLOCKED"]
    solve_time_ms: float
    hard_violations: int = 0
    fairness_spread: int = 0
    coverage_pct: float = 0.0
    assignments: List[ScheduleAssignment] = Field(default_factory=list)
    conflicts: List[ConflictExplanation] = Field(default_factory=list)
    summary: str
    dispatched_alerts: List[Dict[str, Any]] = Field(default_factory=list)
