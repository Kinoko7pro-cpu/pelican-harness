#!/usr/bin/env python3
"""
模块 B + C 统一入口 — harness/evaluate.py
严格遵守《A1_项目统一框架与开发规范.pdf》第 2、3.1、4.2、4.3、5 节接口契约。

统一 CLI 命令：
  python -m harness.evaluate <html_path> --out <eval.json>

说明：
  - 若不传 --out，默认在 <html_path> 同目录生成 eval.json 与 shots/*.png
  - 自动优先使用 Playwright 内置 Chromium；若本机未下载内置浏览器则自动回退复用本机 Google Chrome
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from harness.health_capture import (
    run_health_and_capture,
    run_static_checks,
    start_html_server,
)
from harness.interaction_test import run_interaction_tests


def _launch_browser(p: Any, force_chrome: bool = False) -> Any:
    args = [
        "--use-gl=angle",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--enable-webgl",
    ]
    if force_chrome:
        return p.chromium.launch(channel="chrome", headless=True, args=args)
    try:
        return p.chromium.launch(headless=True, args=args)
    except Exception:
        # 若未运行 playwright install chromium，自动回退复用本机 Chrome
        return p.chromium.launch(channel="chrome", headless=True, args=args)


def _build_feedback_summary(
    static_checks: Dict[str, Any],
    runtime: Dict[str, Any],
    interaction: Dict[str, Any],
) -> str:
    parts: List[str] = []
    if static_checks["passed"]:
        parts.append("Static checks passed.")
    else:
        bad = [k for k in ("has_svg", "has_canvas_2d_in_user_code", "has_external_3d_model") if static_checks[k]]
        parts.append(f"Static checks failed ({', '.join(bad)}).")

    err_cnt = len(runtime["console_errors"]) + len(runtime["page_errors"])
    if runtime["launch_success"]:
        parts.append(f"Launch succeeded with {err_cnt} errors.")
    else:
        parts.append(
            f"Launch failed (errors={err_cnt}, canvas_found={runtime['canvas_found']}, "
            f"non_blank={runtime['non_blank_canvas']})."
        )

    if not runtime["is_animating"]:
        parts.append(f"Warning: scene appears static (frame_diff_mean={runtime['frame_diff_mean']}).")

    parts.append(
        f"Interaction {interaction['trials_passed']}/{interaction['trials_total']} passed."
    )
    return " ".join(parts)


def evaluate_html(
    html_path: Path,
    out_json: Optional[Path] = None,
    use_chrome: bool = False,
) -> Dict[str, Any]:
    from playwright.sync_api import sync_playwright

    if not html_path.exists():
        raise FileNotFoundError(f"HTML 文件不存在: {html_path}")

    out_path = out_json if out_json is not None else (html_path.parent / "eval.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shots_dir = out_path.parent / "shots"

    server, url, raw_html = start_html_server(html_path)
    static_checks = run_static_checks(raw_html)

    try:
        with sync_playwright() as p:
            browser = _launch_browser(p, force_chrome=use_chrome)
            try:
                runtime, screenshots = run_health_and_capture(
                    browser=browser,
                    url=url,
                    static_passed=static_checks["passed"],
                    shots_dir=shots_dir,
                )
                interaction = run_interaction_tests(browser=browser, url=url)
            finally:
                browser.close()
    finally:
        server.shutdown()

    result: Dict[str, Any] = {
        "schema_version": "1.0",
        "html_path": str(html_path),
        "evaluated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "static_checks": static_checks,
        "runtime": runtime,
        "interaction": interaction,
        "screenshots": screenshots,
        "feedback_summary": _build_feedback_summary(static_checks, runtime, interaction),
    }

    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="模块 B+C 统一入口: python -m harness.evaluate <html_path> --out <eval.json>")
    parser.add_argument("html_path", type=Path, help="待评测的单文件 Three.js HTML 路径")
    parser.add_argument("--out", type=Path, default=None, help="eval.json 输出路径（默认同目录 eval.json）")
    parser.add_argument("--use_chrome", action="store_true", help="强制使用本机已安装的 Google Chrome")
    args = parser.parse_args()

    result = evaluate_html(html_path=args.html_path, out_json=args.out, use_chrome=args.use_chrome)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
