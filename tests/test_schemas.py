from __future__ import annotations

import unittest

from pydantic import ValidationError

from career_agent.schemas import (
    GitHubProjectEvidence,
    InterviewQuestion,
    JobReadinessPlan,
    ProjectRanking,
    ProjectRepositoryFitOutputs,
    ResumeExperienceRewrite,
    ResumeProjectAnalysis,
    validate_interview_questions,
    validate_profile_outputs,
    validate_project_outputs,
    validate_project_repository_fit_outputs,
)


class SchemaTests(unittest.TestCase):
    def test_project_schema_accepts_valid_ranking_and_evidence(self) -> None:
        ranking = {
            "main_project": "langgraph",
            "candidates": [
                {
                    "name": "langgraph",
                    "repo_url": "https://github.com/langchain-ai/langgraph",
                    "score": 92,
                    "time_budget_modifiability_score": 88,
                    "evidence_summary": "README mentions agents and memory.",
                    "recommended_modification": "Build a small RAG agent flow.",
                    "rationale": "Matches JD and taste.",
                    "risk": "Framework project needs a concrete business scenario.",
                }
            ],
        }
        evidence = [
            {
                "repo": {
                    "name": "langgraph",
                    "full_name": "langchain-ai/langgraph",
                    "html_url": "https://github.com/langchain-ai/langgraph",
                    "description": "Build resilient agents.",
                    "language": "Python",
                    "stars": 100,
                    "forks": 10,
                    "updated_at": "2026-05-01T00:00:00Z",
                    "topics": ["agents", "langgraph"],
                },
                "readme_url": "https://github.com/langchain-ai/langgraph/blob/main/README.md",
                "readme_excerpt": "README",
                "recent_commits": [],
                "time_budget_modifiability": {
                    "time_budget": "10天",
                    "score": 88,
                    "positive_signals": ["Python"],
                    "risk_signals": ["scope"],
                    "suggested_scope": "small scope",
                },
                "enrichment_errors": [],
            }
        ]

        validated = validate_project_outputs(ranking, evidence)

        self.assertIsInstance(validated.ranking, ProjectRanking)
        self.assertIsInstance(validated.evidence[0], GitHubProjectEvidence)

    def test_project_schema_rejects_missing_repo_url(self) -> None:
        with self.assertRaises(ValidationError):
            ProjectRanking.model_validate(
                {
                    "main_project": "broken",
                    "candidates": [{"name": "broken", "score": 50}],
                }
            )

    def test_project_schema_requires_main_project_to_match_candidate_name(self) -> None:
        with self.assertRaises(ValidationError):
            ProjectRanking.model_validate(
                {
                    "main_project": "fabricated",
                    "candidates": [
                        {
                            "name": "langgraph",
                            "repo_url": "https://github.com/langchain-ai/langgraph",
                            "score": 92,
                            "rationale": "Matches JD.",
                            "risk": "Scope needs trimming.",
                        }
                    ],
                }
            )

    def test_project_repository_fit_schema_accepts_evidence_urls(self) -> None:
        evidence = [
            {
                "repo": {
                    "name": "langgraph",
                    "full_name": "langchain-ai/langgraph",
                    "html_url": "https://github.com/langchain-ai/langgraph",
                    "description": "Build resilient agents.",
                    "language": "Python",
                    "stars": 100,
                    "forks": 10,
                    "updated_at": "2026-05-01T00:00:00Z",
                    "topics": ["agents", "langgraph"],
                },
                "readme_excerpt": "README",
                "recent_commits": [],
                "time_budget_modifiability": {
                    "time_budget": "10天",
                    "score": 88,
                    "positive_signals": ["Python"],
                    "risk_signals": ["scope"],
                    "suggested_scope": "small scope",
                },
            }
        ]
        profiles = [
            {
                "repo_url": "https://github.com/langchain-ai/langgraph",
                "project_purpose": "Build stateful agent workflows.",
                "domain": "agent_rag",
                "core_capabilities": ["workflow"],
                "implementation_surface": "Small smoke-test workflow.",
                "evidence_strength": "strong",
                "evidence_refs": ["repo:https://github.com/langchain-ai/langgraph"],
                "evidence_gaps": [],
                "prompt_injection_risk": "",
            }
        ]
        evaluations = [
            {
                "repo_url": "https://github.com/langchain-ai/langgraph",
                "role_fit_score": 90,
                "resume_gap_coverage_score": 80,
                "interview_story_score": 85,
                "time_feasibility_score": 88,
                "overall_fit_score": 86,
                "recommended_modification": "Build a small workflow.",
                "resume_positioning": "Use as an Agent workflow project.",
                "interview_talk_track": "Discuss state, tools and tests.",
                "risk_flags": ["scope"],
                "decision": "recommend",
                "rationale": "Evidence and resume match.",
            }
        ]

        validated = validate_project_repository_fit_outputs(profiles, evaluations, evidence)

        self.assertIsInstance(validated, ProjectRepositoryFitOutputs)

    def test_project_repository_fit_schema_rejects_unknown_urls(self) -> None:
        evidence = [
            {
                "repo": {
                    "name": "langgraph",
                    "full_name": "langchain-ai/langgraph",
                    "html_url": "https://github.com/langchain-ai/langgraph",
                    "description": "Build resilient agents.",
                    "language": "Python",
                    "stars": 100,
                    "forks": 10,
                    "updated_at": "2026-05-01T00:00:00Z",
                    "topics": ["agents"],
                },
                "time_budget_modifiability": {
                    "time_budget": "10天",
                    "score": 88,
                    "positive_signals": ["Python"],
                    "risk_signals": ["scope"],
                    "suggested_scope": "small scope",
                },
            }
        ]
        profiles = [
            {
                "repo_url": "https://github.com/example/fabricated",
                "project_purpose": "Fabricated project.",
                "domain": "agent_rag",
                "core_capabilities": [],
                "implementation_surface": "Unknown.",
                "evidence_strength": "weak",
                "evidence_refs": [],
                "evidence_gaps": ["missing evidence"],
                "prompt_injection_risk": "",
            }
        ]
        evaluations = [
            {
                "repo_url": "https://github.com/example/fabricated",
                "role_fit_score": 10,
                "resume_gap_coverage_score": 10,
                "interview_story_score": 10,
                "time_feasibility_score": 10,
                "overall_fit_score": 10,
                "recommended_modification": "Do not use.",
                "resume_positioning": "N/A",
                "interview_talk_track": "N/A",
                "risk_flags": ["not in evidence"],
                "decision": "reject",
                "rationale": "Not in evidence.",
            }
        ]

        with self.assertRaises(ValidationError):
            validate_project_repository_fit_outputs(profiles, evaluations, evidence)

    def test_profile_schema_accepts_readiness_rewrite_and_project_analysis(self) -> None:
        readiness = {
            "status": "可以开始小范围投递，但要同步补强项目证据。",
            "ready_to_apply": "conditional",
            "key_blockers": ["项目证据不足"],
            "priority_actions": ["补 smoke test"],
            "seven_day_plan": ["完成一版可投简历"],
            "fourteen_day_plan": ["开始投递并复盘"],
            "thirty_day_plan": ["补一个完整项目证据"],
            "risks": ["不承诺录用概率"],
        }
        rewrite = {
            "source_experience_summary": "Python Agent demo",
            "rewritten_bullets": ["基于 Python 构建 Agent demo。"],
            "rewrite_notes": ["重构表达，不新增事实。"],
            "truth_checklist": ["确认是否真实使用 Python"],
            "uncertain_claims": ["指标需要用户确认"],
        }
        project_analysis = {
            "recommended_order": ["Career Copilot Agent"],
            "project_cards": [
                {
                    "project_name": "Career Copilot Agent",
                    "current_evidence": ["Python"],
                    "packaging_angle": "Agent 工程闭环",
                    "evidence_gaps": ["缺少测试证据"],
                    "upgrade_plan": ["补测试"],
                    "interview_talk_track": "讲清状态流和验证。",
                    "risk": "别夸大上线经验。",
                }
            ],
            "overall_risks": ["只基于最新简历"],
        }

        validated = validate_profile_outputs(readiness, rewrite, project_analysis)

        self.assertIsInstance(validated.readiness_plan, JobReadinessPlan)
        self.assertIsInstance(validated.experience_rewrite, ResumeExperienceRewrite)
        self.assertIsInstance(validated.project_analysis, ResumeProjectAnalysis)

    def test_interview_schema_enforces_question_count(self) -> None:
        question = {
            "topic": "Memory",
            "question": "如何设计记忆？",
            "assessment": "工程理解",
            "answer": "区分短期和长期记忆。",
            "follow_up": "如何评估？",
            "pitfall": "只讲概念。",
        }

        questions = validate_interview_questions([question], expected_count=1)

        self.assertIsInstance(questions[0], InterviewQuestion)
        with self.assertRaises(ValueError):
            validate_interview_questions([question], expected_count=2)


if __name__ == "__main__":
    unittest.main()
