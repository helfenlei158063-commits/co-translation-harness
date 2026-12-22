# 多智能体协作翻译流程（harness）

本工具实现《AI 初译的介入作用、评价框架与提升路径》一文第 4 节的六环节流程：
① 任务简报（原文分析智能体起草，人核定）→ ② 初译智能体 → ③ 规则检查（脚本）→ ④ 三个审校智能体并行 → ⑤ 人工裁决 → ⑥ 回写。

适用于各类文本的笔译：报告、论文、书籍、新闻等通用文本，字幕与配音稿，网页与软件界面。三类文本共用同一套流程，只在规则参数和语境核查的阅读单位上有所区别：

| 文本类型 | 分段 | 语境核查智能体的阅读单位 | 额外规则 |
|---|---|---|---|
| 通用文本 | 按句（保留段落编号） | 段落、章节 | 数字、注号、网址、术语库、同词异译、变体词、长度比、标点 |
| 字幕与配音 | 按句或按镜头 | 场景 | 另加每段长度上限 |
| 网页与软件界面 | 按界面字符串 | 页面（layout.tsv） | 另加面包屑导航、邮箱域名 |

命令行版只用 Python 标准库（需 Python 3.11 及以上）；网页版另需 streamlit。

## 五类误译筛查

所有标记都归入论文第 2 节的五类误译：形式、表达、语义与术语、语境与事实、功能。审校智能体的提示词附有五类定义，输出时须标明类型；规则模块直接对应其中可程序化判断的部分，如注号丢失、整段漏译、定语堆叠（一个分句三个以上“的”）、无被动来源的“被”字句、长句一逗到底、括号并列两个译名、来源标注与原文不符、问句数量不一致。`python tests/test_paper_examples.py` 用论文中的 7 个例子检验这些规则。运行后 `work/type_stats.csv` 按类型和环节统计标记条数，网页版在第 3 步显示同样的统计表。

## 1. 模型怎么选

核心原则是**异源分工**：初译、双语审校、目标读者三个角色由三家不同厂商的模型担任，同一家模型的偏好和盲点不会在前后环节互相掩盖；语境核查要一次读完整个网站或整部片子，选上下文长（100 万词元）、单价低的模型。预设见 `config.toml`：

| 角色 | 汉译英预设 `zh2en` | 英译汉预设 `en2zh` | 国内直连预设 `domestic` | 选择理由 |
|---|---|---|---|---|
| ② 初译 | Gemini 4 Argon | GPT-6.1 Sol | 通义千问 qwen3.8-max | 沿用项目中效果较好的初译模型 |
| ④ 双语审校 | DeepSeek-V4-Pro | Gemini 4 Argon | DeepSeek-V4-Pro | 与初译异源；DeepSeek 中文理解强、价格低 |
| ④ 目标读者 | GPT-6.1 Sol | DeepSeek-V4-Pro | DeepSeek-Flash | 读者角色用目标语能力强的模型，且不同于前两者 |
| ④ 语境核查 | DeepSeek-Flash | DeepSeek-Flash | qwen3.8-max | 100 万词元上下文，整站一次读入，单价低 |

换模型只改 `config.toml` 或项目里的 `project.toml`（`[roles.reader]` 等可覆盖预设）。若审校角色与初译同一厂商，程序会提醒。

## 网页版（无需部署，打开即用）

网址：https://helfenlei158063-commits.github.io/co-translation-harness/ 。填入 API Key 即可使用，Key 只在浏览器里直接调用各家模型；`docs/` 目录是网页源码（纯前端，GitHub Pages 托管）。打开网页时会先弹出“翻译文本基本信息”（翻译方向、文本类型、原文文风、译入语风格、术语要求、篇幅、可用的 Key），据此为五个环节推荐模型并说明理由；也可以贴一段原文自动判断，或勾选后在第 2 步上传原文时自动选择模型。推荐规则写在 `docs/core.js` 的 `recommend` 和 `inferInfo` 两个函数里。可选的接口有 DeepSeek、OpenRouter、Google Gemini、OpenAI、Anthropic Claude、通义千问、Kimi、智谱 GLM、豆包（火山方舟）、MiniMax、硅基流动、Mistral、xAI Grok，以及任意 OpenAI 兼容接口（自填地址）。DeepSeek、Gemini、Anthropic 可直接调用，GPT 系列建议经 OpenRouter 调用；个别厂商不允许浏览器直接访问时，页面会提示改用 OpenRouter 或硅基流动。

### Streamlit 版（可选）

`streamlit run app.py` 打开网页工作台：侧栏配置模型名单和 API Key（也可上传 models.csv：role,provider,model,api_key），主页面依次完成原文与简报、初译与审校、人工裁决、定稿与回写。部署成公开网址见 `DEPLOY.md`。

## 2. 准备

```bash
export DEEPSEEK_API_KEY=sk-...      # https://platform.deepseek.com
export GEMINI_API_KEY=...           # Google AI Studio
export OPENAI_API_KEY=sk-...
export DASHSCOPE_API_KEY=sk-...     # 阿里云百炼（用 domestic 预设时）
```

每个项目一个文件夹（见 `projects/`）：

| 文件 | 内容 |
|---|---|
| `project.toml` | 预设、语向、规则参数（邮箱域名白名单、Centre/Center 这类变体词组等） |
| `brief.md` | ① 任务简报：受众、用途、媒介条件、译名原则。所有智能体都会读到它 |
| `termbase.csv` | 术语库（src,tgt,note）；初译只收到本批次出现的条目，规则检查逐条核对 |
| `segments.tsv` | 原文分段（id, src, tgt）。tgt 为空则先初译；已有译文则直接进入审校 |
| `segments.tsv` 的 group 列 | 可选。段落、章节或场景编号，语境核查智能体按此分组通读 |
| `layout.tsv` | 可选，网页项目用。（group, id）按页面排列；同一字符串可出现在多个页面 |

## 3. 运行

```bash
python harness.py analyze projects/新项目     # ① 原文分析，生成 work/brief_draft.md，核改后存为 brief.md
python harness.py run   projects/website     # ②③④ 并生成 work/sheet.csv
# 用 Excel 打开 work/sheet.csv，逐条填写“裁决”列：采纳 / 退回 / 委托方 / 误报，写理由；
# 采纳时填“定稿译文”；需要沉淀的译名在最后一列写“原文=>译文”
python harness.py apply projects/website     # ⑤⑥ 生成定稿、重译清单、委托方报告，回写术语库
python harness.py translate projects/website --ids projects/website/work/retranslate.txt   # 退回的段落带着审校意见重译
python harness.py run   projects/website     # 重译后再审一轮
```

`work/` 中的产物：`review_*.json`（各环节原始意见）、`sheet.csv`（裁决表，多个环节同时标出的排在前面）、`final.tsv`、`client_report.md`（需委托方确认的原文问题）、`ledger.jsonl`（裁决台账）、`usage.jsonl`（每次调用的模型、耗时和词元数，可据此按各家价目表核算费用）。

## 4. 复现论文中的盲测

```bash
python harness.py run projects/documentary --replay replay/documentary   # 通用文本示例：纪录片解说词初译的审校
python harness.py run projects/website --replay replay/website           # 网页示例：用保存的审校输出离线复现，不调用 API
python eval/score.py projects/website                                     # 对照项目组标注统计检出情况（论文表7）
python harness.py run projects/yongle --replay replay/yongle      # 按简报重译 + 规则检查（会查出 14 世纪被改成 15 世纪）
python tests/test_live_path.py                                    # 用本地假服务检查真实 API 调用代码
```

说明：论文中的盲测由同一模型（Claude Opus 5.5）担任各智能体，`replay/` 保存的就是那次的输出；正式使用时按上表接入不同厂商的模型。

## 5. 注意

- 未公开的稿件发给第三方 API 之前，先征得委托方同意；涉密材料不要上传。
- 规则检查只做确定性判断（注号、数字、邮箱、面包屑、术语库、同词异译、变体词），宁可多标，由人裁决。
- 智能体意见一律只是“标记”，是否修改由译者在裁决表中决定并写明理由。
