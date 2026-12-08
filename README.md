# Pelican-on-a-Bicycle 3D Harness (NLP Final Project · Track A / Brief A1)

> **Core Principle:** *The harness is the research contribution; the pelican is the test case.*

本项目为 NLP 期末项目 **Track A / Brief A1** 的团队统一代码仓库。请所有成员和各自使用的 Coding Agent（Claude Code / Cursor / Antigravity / Codex 等）在编写任何代码前，**务必完整阅读仓库根目录的 [`A1_项目统一框架与开发规范.pdf`](./A1_项目统一框架与开发规范.pdf)**。

## 1. 环境初始化

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## 2. 目录结构与模块分工

| 目录 | 对应模块 | 职责 |
| :--- | :--- | :--- |
| `prompts/` | 全员只读 | 冻结主 Prompt (`main_pelican.txt`) 与 2 个 Held-out 泛化 Prompt |
| `harness/` | **模块 B + C** | Playwright 隔离运行、静态合规、报错捕获、虚拟时钟多相位截图、交互双回放测试 (`evaluate.py`) |
| `agent/` | **模块 A** | 大模型 API 适配、同预算对照实验 (`oneshot` / `independent_b3` / `repair_err_only` / `repair_visual`)、成本统计 (`trace.json`) |
| `analysis/` | **模块 D** | 匿名盲评拼图打包、3 人 0–2 分 Rubric 打分汇总、可选 VLM-as-a-Judge、最终结果表格生成 |
| `tests/golden_samples/` | 测试集 | 3 份参考 HTML 成品，专供模块 B+C 开发与自测 |
| `runs/` | 实验产物 | 统一归档所有实验 HTML、原始回复、`eval.json`、`trace.json` 与截图 |

## 3. 给 Coding Agent 的启动 Prompt（直接复制）

```text
请先完整阅读项目根目录下的《A1_项目统一框架与开发规范.pdf》。
我负责其中的【模块 A / 模块 B+C / 模块 D】。请你严格遵守文档中规定的：
1. 目录结构与文件名（不要修改其他模块的文件）；
2. eval.json / trace.json / rubric_scores.csv 的精确字段名与数据类型；
3. 命令行参数接口与冻结 Prompt 约束。

请先列出你准备创建的文件清单与核心函数设计，经我确认后再开始编写代码，并在写完后按照文档第五节的“自测验收标准”跑一遍端到端验证。
```
