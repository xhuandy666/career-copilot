---
name: Career Copilot Agent
description: 面向 AI 和 Agent 实习求职准备的证据优先工作台。
colors:
  bg: "oklch(1 0 0)"
  surface: "oklch(0.972 0.006 255)"
  surface-raised: "oklch(0.988 0.003 255)"
  border: "oklch(0.86 0.012 255)"
  ink: "oklch(0.18 0.018 255)"
  muted: "oklch(0.46 0.018 255)"
  primary: "oklch(0.50 0.18 28)"
  primary-hover: "oklch(0.43 0.17 28)"
  accent: "oklch(0.45 0.10 210)"
  success: "oklch(0.47 0.11 155)"
  warning: "oklch(0.62 0.14 70)"
  danger: "oklch(0.52 0.18 28)"
typography:
  display:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "2rem"
    fontWeight: 650
    lineHeight: 1.15
    letterSpacing: "0"
  headline:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "0"
  title:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 550
    lineHeight: 1.35
rounded:
  sm: "6px"
  md: "8px"
  lg: "12px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.bg}"
    rounded: "{rounded.md}"
    padding: "10px 16px"
  button-secondary:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px 16px"
  input:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px 12px"
  report-card:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "16px"
---

# Design System: Career Copilot Agent

## 1. Overview

**Creative North Star: "安静的分析型工作台"**

Career Copilot Agent 应该像一个专注的工作空间，把敏感的求职材料变得可检查、可行动、可辩护。设计语言保持冷静且产品化：导航熟悉、表单明确、生成结果被拆成可阅读的卡片，并始终带着证据、风险和下一步动作。

系统拒绝装饰性 AI 质感。不使用紫色发光品牌感、不做戏剧化页面加载、不做假 dashboard，也不做 confidence theatre。视觉能量来自清晰层级、可信状态，以及克制的暖色主色，用来标记真正重要的操作。

**关键特征：**

- 报告布局证据优先，来源、状态、风险和不确定性始终可见。
- Project、Profile、Interview、History 和 Settings 共用密度适中、可反复使用的面板语言。
- 色彩克制，一个主操作色加语义状态色，不把颜色当装饰。
- 标准控件、明确标签、可见键盘焦点，支撑高信任工作流。

## 2. Colors

这套色彩以纯白产品表面为基础，用偏冷的中性色建立结构，用受控的 ember 主色承载关键动作。

### 主色

- **Controlled Ember** (`oklch(0.50 0.18 28)`): 用于主运行按钮、当前 workflow 选择、以及带明确文案的危险确认。填充主色上使用白色文字。

### 辅助色

- **Evidence Blue** (`oklch(0.45 0.10 210)`): 用于链接、来源引用和证据导航。不应和主操作抢视觉优先级。

### 语义色

- **Verified Green** (`oklch(0.47 0.11 155)`): 成功状态和已完成 workflow step。
- **Review Amber** (`oklch(0.62 0.14 70)`): 需要复核、证据缺口、部分完成或等待用户确认。
- **Boundary Red** (`oklch(0.52 0.18 28)`): 错误、被拒绝的输出、隐私警告和不安全声明。

### 中性色

- **Pure Work Surface** (`oklch(1 0 0)`): 主内容背景。
- **Quiet Panel** (`oklch(0.972 0.006 255)`): 侧边栏、工具栏和分组面板背景。
- **Raised Sheet** (`oklch(0.988 0.003 255)`): 报告卡片、modal 和嵌套内容组。
- **Cool Hairline** (`oklch(0.86 0.012 255)`): 边框和分隔线。
- **Workbench Ink** (`oklch(0.18 0.018 255)`): 主文本。
- **Secondary Ink** (`oklch(0.46 0.018 255)`): 次级文本，但仍必须可读。

### 命名规则

**证据色规则。** 色彩必须表达动作或状态，不把 accent 当装饰。

**无发光规则。** 避免 AI-purple、霓虹 glow、渐变文字和玻璃面板。产品信任来自清晰。

## 3. Typography

**展示字体：** Inter with system fallbacks
**正文字体：** Inter with system fallbacks
**标签/等宽字体：** 只有 code、provider ID、run ID 和文件路径使用 system mono。

**字体性格：** 字体应熟悉、紧凑、可读。产品 UI 可以使用 Inter，因为目标是被用户信任的熟悉感，而不是视觉新奇。

### 层级

- **Display** (650, 2rem, 1.15): 仅用于页面标题和主要报告标题。
- **Headline** (650, 1.5rem, 1.25): 模块标题和大型 empty state。
- **Title** (600, 1rem, 1.35): 卡片标题、面板标题和行组标签。
- **Body** (400, 0.9375rem, 1.6): 报告文本、解释和辅助文案。长段落保持在 65-75ch 内。
- **Label** (550, 0.8125rem, 1.35): 表单标签、tabs、状态标签和紧凑 metadata。除系统状态标签外，避免全大写。

### 命名规则

**非展示化标签规则。** 按钮、tabs、inputs、表格单元格和状态 chips 使用产品字体层级，不使用表现性 display type。

## 4. Elevation

深度主要靠 tonal layering，而不是阴影。卡片和面板使用表面差异与 1px 边框。阴影只用于 popover、command menu、tooltip 和真正悬浮在页面上的 dialog。

### 阴影词汇

- **Popover** (`0 8px 24px rgb(15 23 42 / 0.10)`): 菜单、combobox 列表和小型浮层。
- **Dialog** (`0 18px 48px rgb(15 23 42 / 0.14)`): Modal dialog 和危险确认。

### 命名规则

**静止扁平规则。** 报告卡片和设置面板在静止状态保持扁平。Hover 可以调整边框色或背景，不添加重阴影。

## 5. Components

### 按钮

- **Shape:** 8px radius。
- **Primary:** Controlled Ember 背景、白色文字、中等字重，可在左侧放图标。
- **Hover / Focus:** 背景略微加深。使用可见的 2px focus ring 和 offset。
- **Secondary / Ghost:** 使用 Raised Sheet 或透明背景加 Cool Hairline 边框。白色表面上 ghost button 必须有可见边界。
- **Loading:** 用稳定文案和内联进度指示替代按钮文案，宽度不能跳动。

### 状态标签

- **Style:** 小型状态 chips 使用语义文字和低 chroma 染色背景。
- **State:** 状态重要时加入图标或文本标签，不能只靠颜色。

### 卡片 / 容器

- **Corner Style:** 报告卡片和 empty state 使用 12px，紧凑面板使用 8px。
- **Background:** 主背景上使用 Raised Sheet，侧边栏和工具栏使用 Quiet Panel。
- **Shadow Strategy:** 默认不使用卡片阴影。
- **Border:** 1px Cool Hairline。
- **Internal Padding:** 紧凑模式 16px，主报告卡片 24px。

### 输入 / 字段

- **Style:** 标签在输入框上方，白色背景，1px 边框，8px radius。
- **Focus:** 使用主色 focus ring，并留出清楚 offset。
- **Error / Disabled:** 错误文本放在输入框下方。Disabled 降低透明度但保持标签可读。

### 导航

- **Style:** 桌面端左侧 sidebar，小屏端使用顶层模块 tabs。
- **Typography:** 14px 到 15px 标签，图标加文字。
- **States:** Active item 使用轻微主色染色背景和强文本。Hover 只改变背景。
- **Mobile:** 次级配置折叠到 drawer 或 tabs，不依赖隐藏 hover menu。

### 报告卡片

报告卡片渲染结构化 JSON，而不是原始 Markdown 大段文本。每张卡片应暴露标题、证据、决策、风险、下一步动作，以及必要时的复制/导出操作。

### 任务运行区

运行区域显示所选模块、必填输入、provider/model、隐私状态和任务状态。Loading 使用 skeleton rows 和 step indicators。错误以内联形式保留，并给出 retry 指引。

## 6. Do's and Don'ts

### 应该：

- **应该** 先把 Project、Profile 和 Interview 输出渲染为结构化卡片，Markdown 作为导出或辅助视图。
- **应该** 保持主操作稀少，并在模块间一致。
- **应该** 清楚展示证据引用、schema 失败、provider 失败和隐私状态。
- **应该** 为每个报告表面提供 empty、loading、partial、failed 和 success 状态。
- **应该** 使用可键盘聚焦的控件，并把标签放在所有输入框上方。

### 不要：

- **不要** 使用 AI-purple 渐变、霓虹 glow、渐变文字或装饰性玻璃效果。
- **不要** 把 LLM/provider 错误藏在泛泛的 toast 里。
- **不要** 展示录用概率、虚假 confidence 或未验证的实时岗位可用性。
- **不要** 在已有 JSON 时只提供长篇 Markdown 报告页。
- **不要** 使用装饰性状态点、重复全大写 eyebrow、假产品截图或戏剧化 motion。
