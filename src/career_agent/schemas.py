"""Pydantic schemas for Career Copilot structured outputs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    ValidationError,
    field_validator,
    model_validator,
)


class GitHubRepoMetadata(BaseModel):
    """Normalized GitHub repository metadata."""

    name: str
    full_name: str
    html_url: HttpUrl
    description: str = ""
    language: str | None = None
    stars: int = Field(ge=0)
    forks: int = Field(ge=0)
    updated_at: str = ""
    topics: list[str] = Field(default_factory=list)


class ModifiabilityScore(BaseModel):
    """Project modifiability score for the user's time budget."""

    time_budget: str
    score: int = Field(ge=0, le=100)
    positive_signals: list[str] = Field(default_factory=list)
    risk_signals: list[str] = Field(default_factory=list)
    suggested_scope: str


class RecentCommit(BaseModel):
    """Recent GitHub commit evidence."""

    sha: str = ""
    message: str = ""
    date: str = ""
    html_url: str = ""


class GitHubProjectEvidence(BaseModel):
    """Evidence pack used by the project module."""

    repo: GitHubRepoMetadata
    readme_url: str = ""
    readme_excerpt: str = ""
    recent_commits: list[RecentCommit] = Field(default_factory=list)
    time_budget_modifiability: ModifiabilityScore
    enrichment_errors: list[str] = Field(default_factory=list)


class ProjectCandidate(BaseModel):
    """A project candidate selected by the LLM."""

    name: str
    repo_url: HttpUrl
    score: int = Field(ge=0, le=100)
    rationale: str
    risk: str
    time_budget_modifiability_score: int | None = Field(default=None, ge=0, le=100)
    four_day_modifiability_score: int | None = Field(default=None, ge=0, le=100)
    evidence_summary: str = ""
    recommended_modification: str = ""


class ProjectRanking(BaseModel):
    """Project ranking output."""

    candidates: list[ProjectCandidate]
    main_project: str

    @field_validator("candidates")
    @classmethod
    def _has_candidates(cls, value: list[ProjectCandidate]) -> list[ProjectCandidate]:
        if not value:
            raise ValueError("candidates must not be empty")
        return value

    @model_validator(mode="after")
    def _main_project_matches_candidate(self) -> ProjectRanking:
        candidate_names = {candidate.name.strip().casefold() for candidate in self.candidates}
        if self.main_project.strip().casefold() not in candidate_names:
            raise ValueError("main_project must match one of candidates[*].name")
        return self


class RepositoryProfileCard(BaseModel):
    """Evidence-backed profile of one GitHub repository."""

    repo_url: HttpUrl
    project_purpose: str
    domain: str
    core_capabilities: list[str] = Field(default_factory=list)
    implementation_surface: str
    evidence_strength: Literal["strong", "medium", "weak"]
    evidence_refs: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    prompt_injection_risk: str = ""


class ProjectFitEvaluation(BaseModel):
    """User-fit evaluation for one profiled GitHub repository."""

    repo_url: HttpUrl
    role_fit_score: int = Field(ge=0, le=100)
    resume_gap_coverage_score: int = Field(ge=0, le=100)
    interview_story_score: int = Field(ge=0, le=100)
    time_feasibility_score: int = Field(ge=0, le=100)
    overall_fit_score: int = Field(ge=0, le=100)
    recommended_modification: str
    resume_positioning: str
    interview_talk_track: str
    risk_flags: list[str] = Field(default_factory=list)
    decision: Literal["recommend", "backup", "reject"]
    rationale: str


class ProjectRepositoryFitOutputs(BaseModel):
    """Validated repository profiles and fit evaluations."""

    repository_profiles: list[RepositoryProfileCard]
    fit_evaluations: list[ProjectFitEvaluation]
    evidence: list[GitHubProjectEvidence]

    @field_validator("repository_profiles")
    @classmethod
    def _has_profiles(
        cls,
        value: list[RepositoryProfileCard],
    ) -> list[RepositoryProfileCard]:
        if not value:
            raise ValueError("repository_profiles must not be empty")
        return value

    @field_validator("fit_evaluations")
    @classmethod
    def _has_evaluations(
        cls,
        value: list[ProjectFitEvaluation],
    ) -> list[ProjectFitEvaluation]:
        if not value:
            raise ValueError("fit_evaluations must not be empty")
        return value

    @model_validator(mode="after")
    def _urls_match_evidence(self) -> ProjectRepositoryFitOutputs:
        evidence_urls = {str(item.repo.html_url).rstrip("/") for item in self.evidence}
        profile_urls = {str(item.repo_url).rstrip("/") for item in self.repository_profiles}
        evaluation_urls = {str(item.repo_url).rstrip("/") for item in self.fit_evaluations}
        if not profile_urls.issubset(evidence_urls):
            raise ValueError("repository_profiles repo_url must come from evidence")
        if not evaluation_urls.issubset(profile_urls):
            raise ValueError("fit_evaluations repo_url must match repository_profiles")
        return self


class JobReadinessPlan(BaseModel):
    """Job-search readiness diagnosis and action plan."""

    status: str
    ready_to_apply: str
    key_blockers: list[str] = Field(default_factory=list)
    priority_actions: list[str] = Field(default_factory=list)
    seven_day_plan: list[str] = Field(default_factory=list)
    fourteen_day_plan: list[str] = Field(default_factory=list)
    thirty_day_plan: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class ResumeExperienceRewrite(BaseModel):
    """Resume experience rewrite with truthfulness guardrails."""

    source_experience_summary: str
    rewritten_bullets: list[str] = Field(default_factory=list)
    rewrite_notes: list[str] = Field(default_factory=list)
    truth_checklist: list[str] = Field(default_factory=list)
    uncertain_claims: list[str] = Field(default_factory=list)


class ResumeProjectCard(BaseModel):
    """Resume-backed project analysis card."""

    project_name: str
    current_evidence: list[str] = Field(default_factory=list)
    packaging_angle: str
    evidence_gaps: list[str] = Field(default_factory=list)
    upgrade_plan: list[str] = Field(default_factory=list)
    interview_talk_track: str
    risk: str


class ResumeProjectAnalysis(BaseModel):
    """Analysis of projects already present in the latest resume."""

    recommended_order: list[str] = Field(default_factory=list)
    project_cards: list[ResumeProjectCard] = Field(default_factory=list)
    overall_risks: list[str] = Field(default_factory=list)


class ProfileOutputs(BaseModel):
    """Validated profile outputs."""

    readiness_plan: JobReadinessPlan
    experience_rewrite: ResumeExperienceRewrite
    project_analysis: ResumeProjectAnalysis


class InterviewQuestion(BaseModel):
    """Structured interview question."""

    topic: str = ""
    question: str
    assessment: str = ""
    answer: str
    follow_up: str = ""
    pitfall: str = ""


class ProjectOutputs(BaseModel):
    """Validated project structured outputs."""

    ranking: ProjectRanking
    evidence: list[GitHubProjectEvidence]


class EvalJudgeDimension(BaseModel):
    """One dimension in an LLM-as-judge evaluation."""

    name: str
    score: int = Field(ge=0, le=100)
    rationale: str
    evidence: list[str] = Field(default_factory=list)
    improvement: str


class EvalJudgeResult(BaseModel):
    """Structured LLM-as-judge result for one eval case."""

    verdict: Literal["pass", "borderline", "fail"]
    overall_score: int = Field(ge=0, le=100)
    summary: str
    dimensions: list[EvalJudgeDimension]
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)


def validate_project_outputs(
    ranking: Any,
    evidence: Any,
) -> ProjectOutputs:
    """Validate project ranking and GitHub evidence."""
    return ProjectOutputs.model_validate({"ranking": ranking, "evidence": evidence})


def validate_project_repository_fit_outputs(
    repository_profiles: Any,
    fit_evaluations: Any,
    evidence: Any,
) -> ProjectRepositoryFitOutputs:
    """Validate repository profiles and fit evaluations."""
    return ProjectRepositoryFitOutputs.model_validate(
        {
            "repository_profiles": repository_profiles,
            "fit_evaluations": fit_evaluations,
            "evidence": evidence,
        }
    )


def validate_profile_outputs(
    readiness_plan: Any,
    experience_rewrite: Any,
    project_analysis: Any,
) -> ProfileOutputs:
    """Validate profile readiness, rewrite, and project analysis outputs."""
    return ProfileOutputs.model_validate(
        {
            "readiness_plan": readiness_plan,
            "experience_rewrite": experience_rewrite,
            "project_analysis": project_analysis,
        }
    )


def validate_interview_questions(
    questions: Any,
    *,
    expected_count: int,
) -> list[InterviewQuestion]:
    """Validate interview questions and enforce exact count."""
    if not isinstance(questions, list):
        raise ValueError("questions must be a list")
    if len(questions) != expected_count:
        raise ValueError(f"questions count mismatch: expected {expected_count}, got {len(questions)}")
    try:
        return [InterviewQuestion.model_validate(item) for item in questions]
    except ValidationError:
        raise


def validate_eval_judge_result(result: Any) -> EvalJudgeResult:
    """Validate an LLM-as-judge result."""
    return EvalJudgeResult.model_validate(result)
