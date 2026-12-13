# A1 Pelican-on-a-Bicycle 3D Harness — Experimental Summary Report

- Generated at: `2026-12-13 09:22 UTC`
- Total experiment runs analyzed: `24`

## 1. Main Task Results (`main_pelican`)

| Model | Condition | N | Static % | Launch % | Anim % | Interact % | Blind Total (0–8) | Recog | Vehic | Coord | Visual | Avg Calls | Avg Tokens | Avg Cost | Cost/Success | Wall (s) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `deepseek-flash` | `oneshot` | 2 | 100.0% | 100.0% | 100.0% | 100.0% | 7.00 ± 0.94 | 2.00 | 1.83 | 1.50 | 1.67 | 1.0 | 45,043 | $0.0539 | $0.0539 | 248.1 |
| `deepseek-flash` | `independent_b3` | 2 | 100.0% | 100.0% | 100.0% | 100.0% | 7.33 ± 0.47 | 1.83 | 2.00 | 2.00 | 1.50 | 3.0 | 158,144 | $0.1894 | $0.1894 | 3524.2 |
| `deepseek-flash` | `repair_err_only` | 2 | 100.0% | 50.0% | 50.0% | 50.0% | 4.00 ± 5.66 | 1.00 | 1.00 | 1.00 | 1.00 | 3.0 | 105,404 | $0.0693 | $0.1386 | 1818.6 |
| `deepseek-flash` | `repair_visual` | 2 | 100.0% | 100.0% | 100.0% | 100.0% | 6.67 ± 0.47 | 2.00 | 1.67 | 1.67 | 1.33 | 3.0 | 154,142 | $0.1278 | $0.1278 | 1359.1 |
| `gpt-6.1-terra` | `oneshot` | 2 | 100.0% | 50.0% | 50.0% | 50.0% | 0.67 ± 0.94 | 0.17 | 0.17 | 0.00 | 0.33 | 1.0 | 6,058 | $0.0299 | $0.0598 | 214.6 |
| `gpt-6.1-terra` | `independent_b3` | 2 | 100.0% | 100.0% | 100.0% | 100.0% | 3.33 ± 0.47 | 0.83 | 1.17 | 0.50 | 0.83 | 3.0 | 17,440 | $0.0860 | $0.0860 | 605.3 |
| `gpt-6.1-terra` | `repair_err_only` | 2 | 100.0% | 100.0% | 100.0% | 87.5% | 3.33 ± 2.83 | 0.83 | 1.17 | 0.67 | 0.67 | 3.0 | 28,345 | $0.0983 | $0.0983 | 570.8 |
| `gpt-6.1-terra` | `repair_visual` | 2 | 100.0% | 100.0% | 100.0% | 62.5% | 3.17 ± 0.71 | 1.00 | 0.67 | 0.50 | 1.00 | 3.0 | 26,122 | $0.0858 | $0.0858 | 617.3 |

## 2. Held-out Generalization Results

| Task | Model | Condition | N | Launch % | Interact % | Blind Total (0–8) | Avg Calls | Avg Tokens | Cost/Success |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `heldout_bear_tricycle` | `deepseek-flash` | `oneshot` | 1 | 100.0% | 100.0% | 4.33 | 1.0 | 54,974 | $0.0329 |
| `heldout_bear_tricycle` | `deepseek-flash` | `repair_visual` | 1 | 100.0% | 100.0% | 6.00 | 3.0 | 149,439 | $0.0775 |
| `heldout_bear_tricycle` | `gpt-6.1-terra` | `oneshot` | 1 | 0.0% | 0.0% | 0.00 | 1.0 | 5,506 | — |
| `heldout_bear_tricycle` | `gpt-6.1-terra` | `repair_visual` | 1 | 100.0% | 100.0% | 6.00 | 3.0 | 31,483 | $0.0984 |
| `heldout_penguin_scooter` | `deepseek-flash` | `oneshot` | 1 | 0.0% | 0.0% | 0.00 | 1.0 | 65,671 | — |
| `heldout_penguin_scooter` | `deepseek-flash` | `repair_visual` | 1 | 100.0% | 100.0% | 4.67 | 3.0 | 134,654 | $0.1116 |
| `heldout_penguin_scooter` | `gpt-6.1-terra` | `oneshot` | 1 | 100.0% | 75.0% | 2.33 | 1.0 | 6,406 | $0.0316 |
| `heldout_penguin_scooter` | `gpt-6.1-terra` | `repair_visual` | 1 | 100.0% | 100.0% | 5.00 | 3.0 | 27,988 | $0.0878 |

## 3. Round-by-Round Repair Progression

| Model | Condition | Round | N | Launch % | Anim % | Interact % | Avg Errors |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `deepseek-flash` | `independent_b3` | R1 | 2 | 100.0% | 100.0% | 100.0% | 0.00 |
| `deepseek-flash` | `independent_b3` | R2 | 2 | 50.0% | 50.0% | 50.0% | 0.00 |
| `deepseek-flash` | `independent_b3` | R3 | 2 | 100.0% | 100.0% | 100.0% | 0.00 |
| `deepseek-flash` | `repair_err_only` | R1 | 2 | 100.0% | 100.0% | 100.0% | 0.00 |
| `deepseek-flash` | `repair_err_only` | R2 | 2 | 100.0% | 100.0% | 50.0% | 0.00 |
| `deepseek-flash` | `repair_err_only` | R3 | 2 | 50.0% | 50.0% | 50.0% | 0.00 |
| `deepseek-flash` | `repair_visual` | R1 | 4 | 100.0% | 100.0% | 93.8% | 0.00 |
| `deepseek-flash` | `repair_visual` | R2 | 4 | 75.0% | 75.0% | 68.8% | 0.00 |
| `deepseek-flash` | `repair_visual` | R3 | 4 | 100.0% | 100.0% | 100.0% | 0.00 |
| `gpt-6.1-terra` | `independent_b3` | R1 | 2 | 50.0% | 50.0% | 50.0% | 0.50 |
| `gpt-6.1-terra` | `independent_b3` | R2 | 2 | 0.0% | 0.0% | 0.0% | 1.00 |
| `gpt-6.1-terra` | `independent_b3` | R3 | 2 | 100.0% | 100.0% | 100.0% | 0.00 |
| `gpt-6.1-terra` | `repair_err_only` | R1 | 2 | 50.0% | 50.0% | 50.0% | 0.50 |
| `gpt-6.1-terra` | `repair_err_only` | R2 | 2 | 100.0% | 100.0% | 50.0% | 0.00 |
| `gpt-6.1-terra` | `repair_err_only` | R3 | 2 | 100.0% | 100.0% | 87.5% | 0.00 |
| `gpt-6.1-terra` | `repair_visual` | R1 | 4 | 75.0% | 75.0% | 50.0% | 0.25 |
| `gpt-6.1-terra` | `repair_visual` | R2 | 4 | 100.0% | 100.0% | 81.2% | 0.00 |
| `gpt-6.1-terra` | `repair_visual` | R3 | 4 | 100.0% | 100.0% | 81.2% | 0.00 |

## 4. Inter-Rater Reliability (Human Blind Rubric)

- Raters (`3`): `226010489`, `226040178`, `226040180`
- Multi-rated blind items: `24` / `24`

| Dimension | Pairs | Exact Agree | Within-1 Agree | Pairwise MAD | Item-Mean MAD | Krippendorff's α (ordinal) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `recognizability` | 72 | 75.0% | 100.0% | 0.250 | 0.167 | 0.781 |
| `vehicle_structure` | 72 | 61.1% | 97.2% | 0.417 | 0.278 | 0.637 |
| `coordination` | 72 | 58.3% | 97.2% | 0.444 | 0.278 | 0.648 |
| `visual_quality` | 72 | 63.9% | 100.0% | 0.361 | 0.241 | 0.616 |
| `total` | 72 | 43.1% | 75.0% | 0.972 | 0.602 | 0.865 |

## 5. VLM-as-a-Judge vs. Human Blind Scores

_Optional: run `python -m analysis.vlm_judge` and re-run `summarize.py` to populate._
