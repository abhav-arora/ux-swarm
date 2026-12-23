"""Validated protocol shared by the planner, runner, and reports."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

VERSION = "1.0"
DEFAULT_MODEL = "gemma4:26b-a4b-it-qat"
Mode = Literal["pointer", "keyboard"]
Kind = Literal["upcoming", "detail", "navigation", "restricted", "read"]
Verdict = Literal["PASSED", "FUNCTIONAL_FAILURE", "USER_ABANDONED",
                  "INFRASTRUCTURE_ERROR", "BLOCKED", "INCONCLUSIVE"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    version: Literal["1.0"] = VERSION


class Settings(Record):
    target: str = "fixture"
    provider: Literal["deterministic", "ollama", "openai", "anthropic"] = "ollama"
    model: str = DEFAULT_MODEL
    timezone: str = "Asia/Kolkata"
    pages: int = Field(default=8, ge=1, le=25)
    depth: int = Field(default=2, ge=0, le=3)
    discovery_seconds: int = Field(default=45, ge=1, le=120)
    steps: int = Field(default=15, ge=1, le=30)
    retries: int = Field(default=2, ge=0, le=2)
    session_seconds: int = Field(default=240, ge=5, le=600)
    sessions: int = Field(default=16, ge=1, le=50)
    budget_usd: float = Field(default=0, ge=0, allow_inf_nan=False)
    channel: Literal["chrome", "chromium"] = "chrome"


class Manifest(Record):
    run_id: str
    revision: str
    settings: Settings
    started: str
    finished: str | None = None
    phase: str = "Starting"
    notice: str = ""
    usage: dict = Field(default_factory=dict)


class Evidence(Record):
    id: str
    url: str
    state: str
    heading: str
    snippet: str
    controls: list[dict]
    screenshot: str
    errors: list[str]
    network: list[dict]
    status: int
    mobile_overflow: bool | None = None


class Feature(Record):
    id: str
    kind: Kind
    name: str
    start: str
    url: str
    action: str
    evidence: list[str] = Field(min_length=1)
    access: Literal["public", "blocked"] = "public"
    heading: str = ""


class Case(Record):
    id: str
    feature_ids: list[str] = Field(min_length=1)
    goal: str = Field(min_length=3, max_length=300)
    preconditions: list[str]
    priority: Literal[1, 2, 3]
    steps: int = Field(ge=1, le=30)
    checks: list[Literal["destination", "heading", "future_list", "filter_active",
                         "readable", "gate"]] = Field(min_length=1)
    basis: Literal["observed", "inferred from label"]
    blocked: bool
    behaviors: list[Mode] = Field(min_length=1)


class Persona(Record):
    id: str
    label: str = Field(min_length=2, max_length=70)
    role: Literal["visitor"] = "visitor"
    objective: str = Field(min_length=3, max_length=300)
    expertise: Literal["new", "returning"]
    strategy: Literal["scan", "compare", "sequential", "inspect"]
    constraints: list[str]
    abandon: str = Field(min_length=3, max_length=240)
    behavior: Mode
    eligible: list[str] = Field(min_length=1)
    cost: int = Field(ge=1, le=30, default=3)


class Assignment(Record):
    id: str
    persona_id: str
    case_id: str
    device: Literal["desktop"] = "desktop"
    steps: int = Field(ge=1, le=30)
    seconds: int = Field(ge=5, le=600)
    retries: int = Field(ge=0, le=2)


class Plan(Record):
    assignments: list[Assignment]
    gaps: list[str]
    overall: str
    critical: str
    target_met: bool
    blocked: list[str]


class Result(Record):
    assignment_id: str
    attempt: int
    actions: list[dict] = Field(default_factory=list)
    claim: str = ""
    answer: str = ""
    checks: dict[str, bool] = Field(default_factory=dict)
    verdict: Verdict = "INCONCLUSIVE"
    friction: list[str] = Field(default_factory=list)
    cost: float = 0
    usage: dict = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    seconds: float = 0
    reason: str = ""
    replay: dict = Field(default_factory=dict)
    previous_attempts: list[dict] = Field(default_factory=list)
