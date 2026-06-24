"""Default values for the Career Copilot MVP."""

DEFAULT_TARGET_ROLE = "Agent 开发 / 大模型应用开发 / 算法实习生偏工程落地"
DEFAULT_TIME_BUDGET = "7 天"
DEFAULT_RUN_DEPTH = "smoke-test"
DEFAULT_TASTE = "Python + LangGraph/LangChain + Agent 工程闭环 + Tool Use + Planning + Memory"
DEFAULT_COMPANY_SCOPE = "中国互联网/AI"
DEFAULT_COMPANY_POOL = "中国互联网/AI"
DEFAULT_QUESTIONS = 5
DEFAULT_LLM_PROVIDER = "qwen"
DEFAULT_MODEL = "qwen-flash-character-2026-02-26"
DEFAULT_SEARCH_PROVIDER = "duckduckgo"
DEFAULT_GITHUB_MAX_RESULTS = 10
DEFAULT_GITHUB_ENRICH_MAX_REPOS = 5
DEFAULT_GITHUB_SEARCH_TIMEOUT = 20.0
DEFAULT_JD = "用户尚未提供 JD；按目标岗位与默认 Agent 开发实习方向生成保守方案。"
DEFAULT_RESUME = "用户尚未提供简历；按 Python + Agent 方向入门到普通实习候选人生成保守分层。"

RUN_DEPTHS = {"interview-only", "smoke-test", "local-full-run", "remote-full-run"}

PROFILE_LEVELS = [
    "入门补强",
    "普通实习可投",
    "中厂匹配",
    "大厂冲刺",
    "头部AI/研究型冲刺",
]
