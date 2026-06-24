from __future__ import annotations

import json
import zipfile
from pathlib import Path

from career_agent.github_search import GitHubRepo


def _project_response() -> str:
    return json.dumps(
        {
            "candidate_projects_markdown": "# LLM 项目推荐\n\n推荐 langgraph。",
            "ranking": {
                "main_project": "langgraph",
                "candidates": [
                    {
                        "name": "langgraph",
                        "repo_url": "https://github.com/langchain-ai/langgraph",
                        "score": 91,
                        "rationale": "匹配 JD 与用户 taste。",
                        "risk": "需要真实 API 验证。",
                    }
                ],
            },
            "resume_project_bullets_markdown": "- 基于 LangGraph 构建求职 Agent。",
            "project_interview_qa_markdown": "# 项目 Q&A\n\n## Q1\n能讲清架构。",
        },
        ensure_ascii=False,
    )


def _project_response_with_repos(repos: list[GitHubRepo]) -> str:
    return _project_response_with_repo_url(repos[0].html_url)


def _project_response_with_repo_url(repo_url: str) -> str:
    return json.dumps(
        {
            "candidate_projects_markdown": "# GitHub 项目推荐\n\n推荐 langgraph。",
            "ranking": {
                "main_project": "langgraph",
                "candidates": [
                    {
                        "name": "langgraph",
                        "repo_url": repo_url,
                        "score": 93,
                        "rationale": "匹配 JD 中的 Agent、LangGraph、Tool Use 与用户 taste。",
                        "risk": "需要根据时间预算裁剪功能范围。",
                    }
                ],
            },
            "resume_project_bullets_markdown": "- 基于 LangGraph 改造开源 Agent 项目。",
            "project_interview_qa_markdown": "# 项目 Q&A\n\n## Q1\n能讲清状态图与工具调用。",
        },
        ensure_ascii=False,
    )


def _project_query_plan_response() -> str:
    return json.dumps(
        {
            "domain": "computer_vision",
            "search_queries": [
                "computer vision internship project language:Python",
                "opencv defect detection language:Python",
                "langgraph agent language:Python",
            ],
            "positive_keywords": ["opencv", "inference", "evaluation"],
            "complexity_keywords": ["training from scratch", "distributed"],
            "rationale": "JD 偏视觉应用和 Python 工程，因此优先召回可快速改造的 CV inference 项目。",
        },
        ensure_ascii=False,
    )


def _agent_project_query_plan_response() -> str:
    return json.dumps(
        {
            "domain": "agent_rag",
            "search_queries": [
                "langgraph agent language:Python",
                "tool calling agent language:Python",
            ],
            "positive_keywords": ["agent", "tool calling", "memory"],
            "complexity_keywords": ["distributed", "multi-agent"],
            "rationale": "JD 偏 Agent workflow、Tool Use 和 Memory，因此优先召回 Python Agent 项目。",
        },
        ensure_ascii=False,
    )


def _project_repository_fit_response() -> str:
    repo_url = "https://github.com/langchain-ai/langgraph"
    return json.dumps(
        {
            "repository_profiles": [
                {
                    "repo_url": repo_url,
                    "project_purpose": "LangGraph 是用于构建有状态 Agent workflow 的 Python 框架。",
                    "domain": "agent_rag",
                    "core_capabilities": ["stateful workflow", "tool calling", "memory"],
                    "implementation_surface": "围绕求职场景做一个小型 Agent workflow smoke test。",
                    "evidence_strength": "strong",
                    "evidence_refs": [
                        f"repo:{repo_url}",
                        f"readme:{repo_url}",
                        f"commit:{repo_url}:abc123",
                        f"topic:{repo_url}:agents",
                    ],
                    "evidence_gaps": ["需要用户补充具体业务场景。"],
                    "prompt_injection_risk": "",
                }
            ],
            "fit_evaluations": [
                {
                    "repo_url": repo_url,
                    "role_fit_score": 92,
                    "resume_gap_coverage_score": 86,
                    "interview_story_score": 88,
                    "time_feasibility_score": 84,
                    "overall_fit_score": 89,
                    "recommended_modification": "在时间预算内完成一个可运行的求职 Agent workflow。",
                    "resume_positioning": "可以保守写成基于 LangGraph 的 Agent workflow 改造项目。",
                    "interview_talk_track": "讲清状态图、工具调用、memory checkpoint 和失败处理。",
                    "risk_flags": ["框架项目需要具体业务场景"],
                    "decision": "recommend",
                    "rationale": "README 和 commit 证据匹配 Agent 岗位，适合补强简历中的工程闭环。",
                }
            ],
        },
        ensure_ascii=False,
    )


def _project_repository_fit_response_with_repo_url(repo_url: str) -> str:
    response = json.loads(_project_repository_fit_response())
    response["repository_profiles"][0]["repo_url"] = repo_url
    response["repository_profiles"][0]["evidence_refs"] = [f"repo:{repo_url}"]
    response["fit_evaluations"][0]["repo_url"] = repo_url
    return json.dumps(response, ensure_ascii=False)


def _project_repository_fit_response_with_evidence_ref(evidence_ref: str) -> str:
    response = json.loads(_project_repository_fit_response())
    response["repository_profiles"][0]["evidence_refs"] = [evidence_ref]
    return json.dumps(response, ensure_ascii=False)


def _malformed_project_response() -> str:
    return """{
  "candidate_projects_markdown": "# LLM 项目推荐

推荐 career-copilot-agent。"
  "ranking": {
    "main_project": "career-copilot-agent",
    "candidates": []
  },
  "resume_project_bullets_markdown": "- 基于 LangGraph 构建求职 Agent。",
  "project_interview_qa_markdown": "# 项目 Q&A"
}"""


def _profile_response() -> str:
    return json.dumps(
        {
            "readiness_plan": {
                "status": "可以开始小范围投递，但需要同步补强项目证据。",
                "ready_to_apply": "conditional",
                "key_blockers": ["项目证据还不够完整", "简历 bullet 缺少验证结果"],
                "priority_actions": ["补 smoke test", "改写项目经历", "准备项目问答"],
                "seven_day_plan": ["完成一版可投简历", "补充项目 README 和测试截图"],
                "fourteen_day_plan": ["投递 20 个相关岗位", "复盘反馈并迭代简历"],
                "thirty_day_plan": ["形成稳定投递节奏", "补一个更完整的项目证据"],
                "risks": ["不能承诺录用概率", "不要把计划写成已完成经历"],
            },
            "experience_rewrite": {
                "source_experience_summary": "Python FastAPI LangGraph Agent demo pytest",
                "rewritten_bullets": [
                    "基于 FastAPI 与 LangGraph 搭建求职 Agent demo，沉淀 JD 分析、项目推荐与面试准备的端到端流程。",
                    "使用 pytest 覆盖核心业务编排与 LLM 输出校验，提升报告生成流程的可回归性。",
                ],
                "rewrite_notes": ["把零散技术名词改写为目标、动作、结果结构。"],
                "truth_checklist": ["是否真实使用 LangGraph", "是否真实补充 pytest 用例"],
                "uncertain_claims": ["端到端流程规模和实际使用数据需要用户确认"],
            },
            "project_analysis": {
                "recommended_order": ["Career Copilot Agent"],
                "project_cards": [
                    {
                        "project_name": "Career Copilot Agent",
                        "current_evidence": ["Python", "LangGraph", "pytest"],
                        "packaging_angle": "Agent 工程闭环",
                        "evidence_gaps": ["缺少真实运行截图", "缺少失败恢复说明"],
                        "upgrade_plan": ["补充状态流说明", "补充失败恢复测试"],
                        "interview_talk_track": "先讲问题，再讲架构、取舍和验证。",
                        "risk": "不要把未上线能力说成生产经验。",
                    }
                ],
                "overall_risks": ["已有项目分析只基于最新简历，不混入外部 GitHub 项目。"],
            },
            "job_readiness_plan_markdown": (
                "# 求职准备诊断与行动计划\n\n"
                "当前状态：可以开始小范围投递，但需要同步补强项目证据。\n\n"
                "## 7 天计划\n\n- 完成一版可投简历\n- 补充项目 README 和测试截图"
            ),
            "resume_experience_rewrite_markdown": (
                "# 简历经历优化\n\n"
                "## 可直接粘贴版本\n\n"
                "- 基于 FastAPI 与 LangGraph 搭建求职 Agent demo，沉淀 JD 分析、项目推荐与面试准备的端到端流程。\n\n"
                "## 需要用户确认真实性\n\n- 是否真实使用 LangGraph"
            ),
            "resume_project_analysis_markdown": (
                "# 已有项目分析\n\n"
                "## 主推顺序\n\n1. Career Copilot Agent\n\n"
                "## 风险边界\n\n不要把未上线能力说成生产经验。"
            ),
        },
        ensure_ascii=False,
    )


def _legacy_profile_response() -> str:
    return json.dumps(
        {
            "scorecard": {
                "level": "普通实习可投",
                "strengths": ["Python 项目"],
                "weaknesses": ["生产 Agent 经验不足"],
                "dimensions": [],
                "company_targets": {"冲刺": [], "主投": [], "保底": [], "暂缓": []},
            },
            "resume_project_cards": [
                {
                    "project_name": "Career Copilot Agent",
                    "current_evidence": ["Python", "LangGraph", "pytest"],
                    "packaging_angle": "Agent 工程闭环",
                    "upgrade_plan": ["补充状态流说明", "补充失败恢复测试"],
                    "interview_talk_track": "先讲问题，再讲架构、取舍和验证。",
                    "risk": "不要把未上线能力说成生产经验。",
                }
            ],
            "resume_level_analysis_markdown": (
                "# 简历档次分析\n\n"
                "当前不是实时岗位爬取结果；这是基于简历、目标岗位和公司范围的保守分析。\n\n"
                "## 当前档次\n\n普通实习可投。\n\n"
                "## 投递目标分层\n\n主投 AI 应用团队。\n\n"
                "## 投递节奏\n\n先完善项目再投递。"
            ),
            "resume_project_packaging_markdown": (
                "# 简历包装分析\n\n"
                "当前版本不直接代写整份简历，而是分析项目证据、包装角度、改造路径和面试讲法。\n\n"
                "## Career Copilot Agent\n\n适合包装成 Agent 工程闭环项目。"
            ),
        },
        ensure_ascii=False,
    )


def _github_repos() -> list[GitHubRepo]:
    return [
        GitHubRepo(
            name="langgraph",
            full_name="langchain-ai/langgraph",
            html_url="https://github.com/langchain-ai/langgraph",
            description="Build stateful agents.",
            language="Python",
            stars=12000,
            forks=2100,
            updated_at="2026-05-01T00:00:00Z",
            topics=["agents", "langgraph"],
        ),
        GitHubRepo(
            name="llama_index",
            full_name="run-llama/llama_index",
            html_url="https://github.com/run-llama/llama_index",
            description="Data framework for LLM applications.",
            language="Python",
            stars=45000,
            forks=5100,
            updated_at="2026-04-15T00:00:00Z",
            topics=["rag", "llm"],
        ),
    ]


def _github_project_evidence() -> list[dict[str, object]]:
    return [
        {
            "repo": _github_repos()[0].to_dict(),
            "readme_url": "https://github.com/langchain-ai/langgraph/blob/main/README.md",
            "readme_excerpt": "README: LangGraph supports agents, tool calling, memory and RAG.",
            "recent_commits": [
                {
                    "sha": "abc123",
                    "message": "Improve memory checkpoint examples",
                    "date": "2026-05-20T00:00:00Z",
                    "html_url": "https://github.com/langchain-ai/langgraph/commit/abc123",
                }
            ],
            "time_budget_modifiability": {
                "time_budget": "4 天",
                "score": 88,
                "positive_signals": ["README 可读取", "Python 主语言"],
                "risk_signals": ["框架项目需要自定义业务场景"],
                "suggested_scope": "适合在 4 天内做 smoke-test 改造。",
            },
            "four_day_modifiability": {
                "time_budget": "4 天",
                "score": 88,
                "positive_signals": ["README 可读取", "Python 主语言"],
                "risk_signals": ["框架项目需要自定义业务场景"],
                "suggested_scope": "适合在 4 天内做 smoke-test 改造。",
            },
            "enrichment_errors": [],
        }
    ]


def _interview_response(count: int) -> str:
    questions = [
        {
            "topic": "Tool Use",
            "question": f"Q{i}: 如何设计工具调用？",
            "assessment": "工程抽象",
            "answer": "说明 schema、状态、失败处理。",
            "follow_up": "如何测试？",
            "pitfall": "只讲概念。",
        }
        for i in range(1, count + 1)
    ]
    return json.dumps(
        {
            "concept_explainer_markdown": "# 阶段一\n\nTool Use 原理与工程落地。",
            "senior_interviewer_questions_markdown": f"# 阶段二\n\n共 {count} 个问题。",
            "answer_checklist_markdown": "# 自检\n\n回答要有项目证据。",
            "questions": questions,
        },
        ensure_ascii=False,
    )


def _interview_response_with_concept_sections(count: int) -> str:
    data = json.loads(_interview_response(count))
    data["concept_sections"] = [
        {
            "knowledge_point": "Memory",
            "overview": "Memory 是 Agent 保存和使用上下文经验的机制。",
            "problem_solved": "解决多轮任务中状态丢失和用户偏好无法复用的问题。",
            "system_role": "在 Agent 系统中承接短期上下文、长期偏好和可检索经验。",
            "core_principles": [
                "短期记忆保存当前任务状态。",
                "长期记忆保存可复用偏好、事实和任务经验。",
            ],
            "architecture_and_flow": [
                "输入消息先进入会话状态。",
                "必要信息写入长期存储，下一轮通过检索或规则注入 prompt。",
            ],
            "related_concepts": "Memory 关注可复用状态，RAG 更偏外部知识检索。",
            "implementation": [
                "定义 memory schema。",
                "在图节点中读写记忆。",
                "将检索结果合并进模型上下文。",
            ],
            "patterns_or_pseudocode": "state['memory'].append(extract_user_preference(message))",
            "engineering_challenges": ["记忆污染", "隐私权限", "上下文膨胀"],
            "evaluation": ["记忆命中率", "任务完成率", "用户修正次数"],
            "failure_modes": ["错误记忆被重复使用", "检索结果和当前任务冲突"],
            "project_case": "求职 Agent 可记录目标岗位、时间预算和投递偏好。",
            "interview_talk_track": "我会先区分短期状态和长期偏好，再讲读写时机、评估和回滚。",
        },
        {
            "knowledge_point": "vector database",
            "overview": "向量数据库负责相似度检索，把文本映射到 embedding 后按语义召回。",
            "problem_solved": "解决关键词检索无法覆盖语义相似表达的问题。",
            "system_role": "在求职或 Agent 系统中通常作为 RAG、长期记忆和案例库的召回层。",
            "core_principles": [
                "文本切分后生成 embedding。",
                "查询向量与库中向量按距离或相似度排序。",
            ],
            "architecture_and_flow": [
                "文档清洗、切分、向量化、入库。",
                "查询时召回 top-k，再经过过滤、重排和上下文拼接。",
            ],
            "related_concepts": "向量数据库是存储与召回基础设施，Memory 是上层使用策略。",
            "implementation": [
                "选择 Chroma、Milvus 或 pgvector。",
                "设计 collection、metadata 和过滤条件。",
                "对召回结果做 rerank 与引用追踪。",
            ],
            "patterns_or_pseudocode": "docs = vectordb.similarity_search(query, k=5, filter=metadata)",
            "engineering_challenges": ["召回噪声", "切分粒度", "更新一致性"],
            "evaluation": ["Recall@k", "MRR", "引用准确率"],
            "failure_modes": ["召回无关片段", "embedding 模型更换后索引不一致"],
            "project_case": "求职 Agent 可用向量库检索历史项目、JD 和面试题库。",
            "interview_talk_track": "我会从 embedding、索引、metadata、rerank 和评估闭环讲清楚。",
        },
    ]
    return json.dumps(data, ensure_ascii=False)


def _write_minimal_docx(path: Path, text: str) -> None:
    xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>
</w:document>"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "")
        archive.writestr("word/document.xml", xml)
