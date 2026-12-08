"""Module A: Matched-budget experiment runner (oneshot, independent_b3, repair_err_only, repair_visual).

Usage:
    python -m agent.run_experiment --model <name> --condition <cond> --task <task_id> --seed <int> --budget 3

Outputs runs/<exp_id>/trace.json and round_k/{index.html, raw_response.txt, eval.json, shots/}.
See A1_项目统一框架与开发规范.pdf Sections 1.2, 3.2 & 4.1.
"""

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(description="Run matched-budget generation / repair experiment.")
    parser.add_argument("--model", required=True, help="Model identifier.")
    parser.add_argument(
        "--condition",
        required=True,
        choices=["oneshot", "independent_b3", "repair_err_only", "repair_visual"],
    )
    parser.add_argument("--task", required=True, help="Prompt filename stem under prompts/ (e.g. main_pelican).")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--budget", type=int, default=3)
    args = parser.parse_args()
    raise NotImplementedError(f"Module A: implement experiment runner for {args}")


if __name__ == "__main__":
    main()
