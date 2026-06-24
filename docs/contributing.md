# 贡献指南

这个项目未来会持续扩展模块。协作时最重要的不是一次写很多代码，而是让每次变更都能被理解、验证和回滚。

## 分支建议

- `main`：保持可运行。
- `feature/<short-name>`：新增功能。
- `fix/<short-name>`：缺陷修复。
- `docs/<short-name>`：文档改动。

## Commit 建议

使用简短、可搜索的提交信息：

```text
docs: add architecture overview
test: cover interview question count validation
feat: add profile history storage
fix: handle empty pdf extraction
```

## PR 检查清单

- 说明改动目的和用户影响。
- 标注是否改变 CLI 参数、报告格式、Studio graph、provider 行为或隐私边界。
- 新功能有对应测试或明确说明为什么暂时无法测试。
- 运行并贴出关键验证命令结果。
- 涉及大范围重构、新依赖、数据库、核心架构时，先补 ADR 或设计说明。

## 代码规范

- 优先延续当前 Python 包结构，不为了形式感新增复杂抽象。
- 输入、输出、配置和业务编排保持分层，避免把 CLI、prompt、文件写入混在一起。
- LLM 输出都必须做字段校验和错误提示。
- 用户画像、简历、JD、投递记录按敏感数据处理。
- 新默认值集中放在 `career_agent.defaults`，不要散落在 prompt 或业务逻辑里。

## 依赖规范

新增依赖前先确认：

- 是否真的解决当前问题。
- 是否能被测试覆盖。
- 是否影响 Docker、LangGraph Studio 或 CI。
- 是否引入隐私、安全或成本风险。
