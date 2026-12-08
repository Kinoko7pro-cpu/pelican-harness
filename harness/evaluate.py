"""Unified CLI entry point for Module B + Module C.

Usage:
    python -m harness.evaluate <html_path> --out <eval.json>

Outputs a JSON file conforming strictly to Section 3.1 of A1_项目统一框架与开发规范.pdf.
"""

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a generated Three.js HTML artifact.")
    parser.add_argument("html_path", type=Path, help="Path to the HTML file to evaluate.")
    parser.add_argument("--out", type=Path, required=True, help="Output path for eval.json.")
    args = parser.parse_args()
    raise NotImplementedError(f"Module B+C: implement evaluation pipeline for {args.html_path} -> {args.out}")


if __name__ == "__main__":
    main()
