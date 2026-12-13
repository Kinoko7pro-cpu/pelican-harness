# Pelican-on-a-Bicycle 3D Harness: Executable Visual Feedback for Procedural Three.js Generation

**CUHK-Shenzhen NLP Final Project (CSC5051 / CSC6052 / MDS5110, Fall 2026) — Track A / Brief A1**

> **Research Question:** At a matched budget of `B = 3` model calls, does an iterative repair loop grounded in executable browser errors and multi-phase rendered screenshots outperform one-shot generation and independent sampling on interactive procedural 3D Three.js coding—and what does each successful artifact cost?

---

## Headline Results

We evaluate **2 multimodal API models** (`deepseek-flash` and `gpt-6.1-terra`) across **24 controlled experiments (56 model calls, total API spend \$2.03 USD)** covering the frozen `main_pelican` prompt (4 conditions × 2 seeds) and **2 frozen held-out animal–vehicle variants** (`heldout_bear_tricycle`, `heldout_penguin_scooter`). Every generated HTML artifact is tested in a clean isolated Playwright Chromium context with a deterministic virtual clock and scored independently by **3 blinded human raters** on a 4-criterion 0–2 rubric (total 0–8; **Krippendorff's ordinal α = 0.865**, 97.2%–100.0% within-1 agreement).

- **Held-out Generalization (4/4 unanimous wins for visual repair):** On unseen animal–vehicle tasks, `repair_visual` raises launch success from **50.0% → 100.0%**, camera interaction success from **43.8% → 100.0%**, and blinded quality from **1.67 → 5.42 / 8.00** (rescuing complete one-shot launch failures on both `gpt-6.1-terra / bear_tricycle` `0.00 → 6.00` and `deepseek-flash / penguin_scooter` `0.00 → 4.67`).
- **Weaker / Low-Token Model (`gpt-6.1-terra`, ~6k tokens/call):** Moving from `oneshot` (50% launch, `0.67/8`) to matched budget `B = 3` raises launch success to **100%** and boosts blinded quality by **~5×** (`3.17–3.33 / 8`), though unconstrained visual edits can occasionally regress camera interaction (`62.5%` on `repair_visual` vs. `100%` on `independent_b3`).
- **Stronger Reasoning Model (`deepseek-flash`, ~45k–58k tokens/call):** Already strong in `oneshot` on the familiar pelican prompt (`7.00/8`, 100% launch). Critically, **error-only repair without early stopping (`repair_err_only`) degrades performance** (Round-3 edit regression drops launch to **50%** and score to **4.00/8**), whereas `independent_b3` (`7.33/8`) and `repair_visual` (`6.67/8`, 100% launch & interaction, `2.00/2.00` recognizability) remain robust.

### Main Task (`main_pelican`, N = 2 seeds per condition)

| Model | Condition | N | Launch % | Interact % | Blind Total (0–8) | Avg Calls | Avg Tokens | Avg Cost | Cost / Success | Wall (s) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `deepseek-flash` | `oneshot` | 2 | 100.0% | 100.0% | 7.00 ± 0.94 | 1.0 | 45,043 | \$0.0539 | \$0.0539 | 248.1 |
| `deepseek-flash` | `independent_b3` | 2 | 100.0% | 100.0% | **7.33 ± 0.47** | 3.0 | 158,144 | \$0.1894 | \$0.1894 | 3524.2 |
| `deepseek-flash` | `repair_err_only` | 2 | 50.0% | 50.0% | 4.00 ± 5.66 | 3.0 | 105,404 | \$0.0693 | \$0.1386 | 1818.6 |
| `deepseek-flash` | `repair_visual` | 2 | 100.0% | 100.0% | 6.67 ± 0.47 | 3.0 | 154,142 | \$0.1278 | \$0.1278 | 1359.1 |
| `gpt-6.1-terra` | `oneshot` | 2 | 50.0% | 50.0% | 0.67 ± 0.94 | 1.0 | 6,058 | \$0.0299 | \$0.0598 | 214.6 |
| `gpt-6.1-terra` | `independent_b3` | 2 | 100.0% | 100.0% | **3.33 ± 0.47** | 3.0 | 17,440 | \$0.0860 | \$0.0860 | 605.3 |
| `gpt-6.1-terra` | `repair_err_only` | 2 | 100.0% | 87.5% | 3.33 ± 2.83 | 3.0 | 28,345 | \$0.0983 | \$0.0983 | 570.8 |
| `gpt-6.1-terra` | `repair_visual` | 2 | 100.0% | 62.5% | 3.17 ± 0.71 | 3.0 | 26,122 | \$0.0858 | \$0.0858 | 617.3 |

### Held-out Generalization (`heldout_bear_tricycle` & `heldout_penguin_scooter`)

| Task | Model | Condition | N | Launch % | Interact % | Blind Total (0–8) | Avg Calls | Avg Tokens | Cost / Success |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `heldout_bear_tricycle` | `deepseek-flash` | `oneshot` | 1 | 100.0% | 100.0% | 4.33 | 1.0 | 54,974 | \$0.0329 |
| `heldout_bear_tricycle` | `deepseek-flash` | `repair_visual` | 1 | **100.0%** | **100.0%** | **6.00** | 3.0 | 149,439 | \$0.0775 |
| `heldout_bear_tricycle` | `gpt-6.1-terra` | `oneshot` | 1 | 0.0% | 0.0% | 0.00 | 1.0 | 5,506 | — |
| `heldout_bear_tricycle` | `gpt-6.1-terra` | `repair_visual` | 1 | **100.0%** | **100.0%** | **6.00** | 3.0 | 31,483 | \$0.0984 |
| `heldout_penguin_scooter` | `deepseek-flash` | `oneshot` | 1 | 0.0% | 0.0% | 0.00 | 1.0 | 65,671 | — |
| `heldout_penguin_scooter` | `deepseek-flash` | `repair_visual` | 1 | **100.0%** | **100.0%** | **4.67** | 3.0 | 134,654 | \$0.1116 |
| `heldout_penguin_scooter` | `gpt-6.1-terra` | `oneshot` | 1 | 100.0% | 75.0% | 2.33 | 1.0 | 6,406 | \$0.0316 |
| `heldout_penguin_scooter` | `gpt-6.1-terra` | `repair_visual` | 1 | **100.0%** | **100.0%** | **5.00** | 3.0 | 27,988 | \$0.0878 |

Full tables (including Round 1 → Round 3 progression and per-dimension inter-rater reliability) are in [`analysis/reports/summary_report.md`](./analysis/reports/summary_report.md) and [`analysis/reports/tables.tex`](./analysis/reports/tables.tex). Visual before/after comparisons can be viewed by opening [`analysis/reports/repair_showcase.html`](./analysis/reports/repair_showcase.html) in any browser.

---

## Environment & Exact Model Versions

- **Runtime:** Python 3.10+ for `agent/` and `harness/` (`analysis/` runs with Python 3.9+ standard library only).
- **Dependencies:** See [`requirements.txt`](./requirements.txt) (`playwright>=1.48.0`, `pillow>=10.0.0`, `numpy>=1.26.0`, plus Chromium via `playwright install chromium`).
- **Models & Execution Dates:**
  - `deepseek-flash` via OpenAI-compatible Chat Completions gateway (runs executed Dec 10–11, 2026; 12 runs / 28 calls; 1,330,202 tokens; \$1.1816 USD).
  - `gpt-6.1-terra` via OpenAI-compatible Chat Completions gateway (runs executed Dec 12, 2026; 12 runs / 28 calls; 227,315 tokens; \$0.8449 USD).
- **Frozen Prompts:** [`prompts/main_pelican.txt`](./prompts/main_pelican.txt) (verbatim from Brief A1), [`prompts/heldout_bear_tricycle.txt`](./prompts/heldout_bear_tricycle.txt), and [`prompts/heldout_penguin_scooter.txt`](./prompts/heldout_penguin_scooter.txt).

---

## Reproducibility Commands

### 1. Reproduce All Main Tables & Repair Showcase from Archived Traces (No API Key Needed)

Uses only the Python standard library on the archived `runs/`, `analysis/rubric_scores.csv`, and `analysis/blind_mapping.json`:

```bash
python3 -m analysis.summarize
```

This regenerates:
- `analysis/reports/summary_report.md` (all Markdown tables)
- `analysis/reports/tables.tex` (LaTeX `booktabs` tables)
- `analysis/reports/repair_showcase.html` (Round 1 vs. Final Round visual gallery)
- `analysis/reports/summary_metrics.json` (structured metrics JSON)

To regenerate the deterministic anonymized blind scoring pack (`BLIND_001`–`BLIND_024` + interactive offline HTML scorer `blind_review.html`):

```bash
python3 -m analysis.prepare_blind --seed 42
```

### 2. Replay Automated Browser Verification on Any Archived HTML Artifact

Install dependencies first:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

Replay isolated static compliance, virtual-clock multi-phase capture, and twin-replay camera interaction checks on any artifact:

```bash
python3 -m harness.evaluate \
  runs/deepseek-flash__repair_visual__pelican__s1/round_3/index.html \
  --out /tmp/replay_eval.json
```

### 3. Run a New Matched-Budget Experiment from Scratch

```bash
export OPENAI_API_KEY="YOUR_API_KEY"
export OPENAI_BASE_URL="https://your-openai-compatible-endpoint/v1"
export PELICAN_PRICES_JSON='{"deepseek-flash":{"input":0.28,"output":0.42}}'

python3 -m agent.run_experiment \
  --model deepseek-flash \
  --condition repair_visual \
  --task main_pelican \
  --seed 1 \
  --budget 3
```

---

## Repository Structure

```text
pelican-harness/
├── prompts/                        # Frozen main prompt & 2 held-out prompt variants
├── harness/                        # Isolated Playwright sandbox, virtual clock, twin-replay interaction checks
│   ├── virtual_clock.js            # Deterministic rAF / performance.now / Date.now controller
│   ├── health_capture.py           # Static checks (no SVG/2D canvas/external 3D), errors, 6-panel capture
│   ├── interaction_test.py         # Same-frame no-op vs. drag/zoom twin-replay tester
│   └── evaluate.py                 # Unified CLI producing eval.json
├── agent/                          # Matched-budget runner & repair loop
│   ├── llm_client.py               # OpenAI-compatible API client with token & cost accounting
│   ├── repair_prompts.py           # Error-only and multimodal visual-feedback prompt builders
│   └── run_experiment.py           # Budget-locked runner (oneshot / independent_b3 / repair_*)
├── analysis/                       # Blind evaluation, inter-rater reliability & report tables
│   ├── rubric.py                   # 0-2 rubric schema, Krippendorff's alpha, Pearson/Spearman
│   ├── prepare_blind.py            # Anonymized shuffle + offline interactive blind_review.html
│   ├── summarize.py                # De-blinding & Markdown/LaTeX/HTML report generation
│   ├── vlm_judge.py                # Optional VLM-as-a-Judge evaluator
│   ├── raw_rubrics/                # Individual unedited CSVs from all 3 blind human raters
│   ├── rubric_scores.csv           # Merged 72-row blind human rubric dataset
│   ├── blind_mapping.json          # De-blinding map (archived post-scoring for reproducibility)
│   └── reports/                    # Final summary_report.md, tables.tex, repair_showcase.html
├── runs/                           # All 24 official experiment traces, HTML files, evals & screenshots
└── tests/                          # Golden reference HTML samples & baseline harness verification output
```

---

## Acknowledgment & Generative-AI Disclosure

This project was completed for **CUHK-Shenzhen CSC5051 / CSC6052 / MDS5110 (Natural Language Processing, Fall 2026)**, adapted from Simon Willison's *Pelican Riding a Bicycle* benchmark and the Track A / Brief A1 specification. AI coding assistants were used to assist in scaffolding, code implementation, and documentation; all experimental design decisions, frozen prompts, automated verification tests, and 3-rater blinded evaluations were designed, executed, and audited by the human team members.
