# ADR 0001: Career Copilot 报告必须由 LLM 或本地模型生成

## 状态

Accepted

## 背景

早期原型可以用离线启发式、固定项目池和模板问答快速演示。但求职报告如果过于模板化，会误导用户对自身层次、项目可行性和面试准备深度的判断。

## 决策

Career Copilot 当前版本不生成离线启发式报告。项目研究、Profile 工作台和面试准备必须调用配置好的 API provider 或本地 OpenAI-compatible 服务。

如果 LLM 不可用，CLI 返回失败码并提示配置方式；Studio graph 返回错误报告。

## 后果

收益：

- 输出质量更依赖用户真实输入和模型推理。
- 避免把模板内容包装成个性化建议。
- 更符合“能投递、能面试、能讲清”的产品目标。

代价：

- 用户必须配置 API key 或本地模型。
- 测试需要 mock LLM。
- 后续需要处理成本、延迟、失败率、JSON 稳定性和 provider fallback。
