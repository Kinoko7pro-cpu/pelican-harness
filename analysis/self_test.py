"""End-to-end self-test for Module D (analysis/).

Creates realistic temporary mock runs/ (2 models x 4 conditions x main + held-out tasks,
conforming strictly to Section 3.1 eval.json and Section 3.2 trace.json schemas, plus valid
minimal PNG contact sheets), then verifies:
  1. analysis.prepare_blind -> anonymized images, blind_mapping.json, rubric_blank.csv, blind_review.html
  2. Zero metadata leakage in blind_pack public artifacts
  3. 3-rater human blind scoring -> inter-rater reliability (Exact, Within-1, MAD, Krippendorff's alpha)
  4. analysis.vlm_judge --provider mock -> vlm_scores.csv + Spearman/Pearson correlation
  5. analysis.summarize -> summary_report.md, tables.tex, repair_showcase.html, summary_metrics.json

Usage:
    python -m analysis.self_test
"""

from __future__ import annotations

import json
import struct
import tempfile
import zlib
from pathlib import Path
from typing import Any, Dict, List

from analysis.prepare_blind import prepare_blind_pack
from analysis.rubric import (
    RUBRIC_FIELDS,
    RubricRow,
    krippendorff_alpha_ordinal,
    pearson_r,
    spearman_rho,
    write_rubric_csv,
)
from analysis.summarize import summarize_experiments
from analysis.vlm_judge import run_vlm_judge


def _make_solid_png(width: int, height: int, rgb: tuple) -> bytes:
    """Create a valid minimal RGB PNG using pure Python stdlib."""
    r, g, b = rgb
    raw_rows = b"".join(b"\x00" + bytes([r, g, b]) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )


def _create_mock_runs(runs_dir: Path) -> int:
    specs = [
        # Main task: 2 models x 4 conditions x 2 seeds
        ("gemini-2.5-pro", "oneshot", "main_pelican", 1, [(True, 0.75, 0, 6200, 0.04)]),
        ("gemini-2.5-pro", "oneshot", "main_pelican", 2, [(False, 0.0, 2, 5900, 0.04)]),
        ("gemini-2.5-pro", "independent_b3", "main_pelican", 1, [(True, 0.75, 0, 18500, 0.12)]),
        (
            "gemini-2.5-pro",
            "repair_err_only",
            "main_pelican",
            1,
            [(False, 0.0, 2, 6000, 0.04), (True, 0.75, 0, 7200, 0.05), (True, 0.75, 0, 7100, 0.05)],
        ),
        (
            "gemini-2.5-pro",
            "repair_visual",
            "main_pelican",
            1,
            [(False, 0.0, 1, 6100, 0.04), (True, 0.75, 0, 8200, 0.055), (True, 1.0, 0, 8400, 0.056)],
        ),
        (
            "gemini-2.5-pro",
            "repair_visual",
            "main_pelican",
            2,
            [(True, 0.5, 0, 6400, 0.042), (True, 0.75, 0, 8100, 0.054), (True, 1.0, 0, 8300, 0.055)],
        ),
        ("gpt-4o-mini", "oneshot", "main_pelican", 1, [(False, 0.0, 3, 4500, 0.008)]),
        (
            "gpt-4o-mini",
            "repair_visual",
            "main_pelican",
            1,
            [(False, 0.0, 2, 4600, 0.008), (True, 0.5, 0, 5800, 0.011), (True, 1.0, 0, 6000, 0.012)],
        ),
        # Held-out generalization tasks
        ("gemini-2.5-pro", "oneshot", "heldout_penguin_scooter", 1, [(True, 0.5, 0, 6000, 0.04)]),
        (
            "gemini-2.5-pro",
            "repair_visual",
            "heldout_penguin_scooter",
            1,
            [(True, 0.5, 0, 6100, 0.04), (True, 1.0, 0, 8000, 0.05)],
        ),
        (
            "gemini-2.5-pro",
            "repair_visual",
            "heldout_bear_tricycle",
            1,
            [(False, 0.0, 1, 6200, 0.04), (True, 1.0, 0, 8100, 0.05)],
        ),
    ]

    for idx, (model, cond, task, seed, rounds_spec) in enumerate(specs):
        exp_id = f"{model}__{cond}__{task}__s{seed}"
        exp_dir = runs_dir / exp_id
        exp_dir.mkdir(parents=True, exist_ok=True)
        trace_rounds: List[Dict[str, Any]] = []

        for r_idx, (launch_ok, inter_rate, n_err, toks, cost) in enumerate(rounds_spec, start=1):
            r_dir = exp_dir / f"round_{r_idx}"
            shots_dir = r_dir / "shots"
            shots_dir.mkdir(parents=True, exist_ok=True)
            (r_dir / "index.html").write_text("<html><body>mock</body></html>", encoding="utf-8")

            screenshots: Dict[str, str] = {}
            if launch_ok:
                color = ((idx * 37 + r_idx * 41) % 255, (idx * 53 + 80) % 255, (r_idx * 71 + 40) % 255)
                cs_file = shots_dir / "contact_sheet.png"
                cs_file.write_bytes(_make_solid_png(64, 36, color))
                screenshots["contact_sheet"] = "shots/contact_sheet.png"

            eval_payload = {
                "schema_version": "1.0",
                "html_path": f"runs/{exp_id}/round_{r_idx}/index.html",
                "evaluated_at": "2026-12-11T10:30:00Z",
                "static_checks": {
                    "has_svg": False,
                    "has_canvas_2d_in_user_code": False,
                    "has_external_3d_model": False,
                    "external_urls": [],
                    "passed": True,
                },
                "runtime": {
                    "launch_success": launch_ok,
                    "console_errors": [f"MockError #{i}" for i in range(n_err)],
                    "page_errors": [],
                    "network_errors": [],
                    "canvas_found": launch_ok,
                    "canvas_size": [1280, 720],
                    "non_blank_canvas": launch_ok,
                    "pixel_std": 35.0 if launch_ok else 0.0,
                    "is_animating": launch_ok,
                    "frame_diff_mean": 7.5 if launch_ok else 0.0,
                    "wall_clock_sec": 5.2,
                },
                "interaction": {
                    "noise_baseline_diff": 0.1,
                    "threshold_used": 1.5,
                    "trials_total": 4,
                    "trials_passed": int(round(inter_rate * 4)),
                    "success_rate": inter_rate,
                    "details": [],
                },
                "screenshots": screenshots,
                "feedback_summary": "OK" if launch_ok else f"Failed with {n_err} errors",
            }
            (r_dir / "eval.json").write_text(json.dumps(eval_payload, indent=2), encoding="utf-8")

            trace_rounds.append(
                {
                    "round_idx": r_idx,
                    "prompt_tokens": 200,
                    "completion_tokens": toks - 200,
                    "total_tokens": toks,
                    "api_latency_sec": 12.0 + r_idx,
                    "estimated_cost_usd": cost,
                    "html_path": f"round_{r_idx}/index.html",
                    "eval_path": f"round_{r_idx}/eval.json",
                    "launch_success": launch_ok,
                    "interaction_success_rate": inter_rate,
                }
            )

        trace_payload = {
            "schema_version": "1.0",
            "exp_id": exp_id,
            "model": model,
            "condition": cond,
            "task_id": task,
            "seed": seed,
            "budget_calls": 1 if cond == "oneshot" else 3,
            "rounds": trace_rounds,
            "summary": {
                "total_calls": 3 if cond == "independent_b3" else len(trace_rounds),
                "total_tokens": sum(r["total_tokens"] for r in trace_rounds),
                "total_cost_usd": round(sum(r["estimated_cost_usd"] for r in trace_rounds), 5),
                "total_wall_clock_sec": round(sum(r["api_latency_sec"] for r in trace_rounds), 2),
                "final_round": len(trace_rounds),
                "final_launch_success": trace_rounds[-1]["launch_success"],
                "final_interaction_rate": trace_rounds[-1]["interaction_success_rate"],
            },
        }
        (exp_dir / "trace.json").write_text(json.dumps(trace_payload, indent=2), encoding="utf-8")

    return len(specs)


def run_self_test() -> None:
    # 0. Unit check statistical primitives
    assert abs((pearson_r([1, 2, 3, 4], [2, 4, 6, 8]) or 0) - 1.0) < 1e-9
    assert abs((spearman_rho([1, 2, 3, 4], [10, 20, 30, 100]) or 0) - 1.0) < 1e-9
    assert abs((krippendorff_alpha_ordinal([[0, 0, 0], [1, 1, 1], [2, 2, 2]]) or 0) - 1.0) < 1e-9

    with tempfile.TemporaryDirectory(prefix="a1_mod_d_test_") as tmp_str:
        tmp = Path(tmp_str)
        runs_dir = tmp / "runs"
        blind_dir = tmp / "blind_pack"
        mapping_path = tmp / "blind_mapping.json"
        reports_dir = tmp / "reports"

        n_exps = _create_mock_runs(runs_dir)

        # 1. Test prepare_blind
        prep = prepare_blind_pack(
            runs_dir=runs_dir,
            out_dir=blind_dir,
            mapping_out=mapping_path,
            seed=42,
            repo_root=tmp,
        )
        assert prep["total_items"] == n_exps, f"Expected {n_exps} items, got {prep['total_items']}"
        assert (blind_dir / "blind_review.html").exists()
        assert (blind_dir / "rubric_blank.csv").exists()
        assert (blind_dir / "blind_manifest.json").exists()
        assert mapping_path.exists()

        # Verify ZERO leakage of model or condition names in public HTML/manifest
        html_text = (blind_dir / "blind_review.html").read_text(encoding="utf-8")
        manifest_text = (blind_dir / "blind_manifest.json").read_text(encoding="utf-8")
        for secret in ("gemini-2.5-pro", "gpt-4o-mini", "repair_visual", "oneshot", "independent_b3"):
            assert secret not in html_text, f"Leakage in blind_review.html: {secret}"
            assert secret not in manifest_text, f"Leakage in blind_manifest.json: {secret}"

        # 2. Simulate 3 human raters filling out rubric CSVs
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        rater_csvs: List[Path] = []
        for rater_idx, rater_id in enumerate(("member_a", "member_b", "member_c")):
            rows: List[RubricRow] = []
            for item in mapping["items"]:
                if not item["launch_success"]:
                    base = 0
                elif item["condition"] == "repair_visual":
                    base = 2
                else:
                    base = 1
                # Slight realistic variation on coordination for rater 2
                coord = max(0, min(2, base - (1 if (rater_idx == 2 and base == 2 and item["task_id"] == "main_pelican") else 0)))
                rows.append(
                    RubricRow(
                        blind_id=item["blind_id"],
                        rater_id=rater_id,
                        recognizability=base,
                        vehicle_structure=base,
                        coordination=coord,
                        visual_quality=base,
                        notes=f"rated by {rater_id}",
                    )
                )
            csv_p = tmp / f"rubric_{rater_id}.csv"
            write_rubric_csv(csv_p, rows)
            rater_csvs.append(csv_p)

        merged_csv = tmp / "rubric_scores_merged.csv"

        # 3. Test VLM judge in mock mode
        vlm_csv = tmp / "vlm_scores.csv"
        vlm_res = run_vlm_judge(
            blind_dir=blind_dir,
            out_csv=vlm_csv,
            provider="mock",
            model="mock-vlm-1",
            resume=False,
        )
        assert vlm_res["total_items"] == n_exps
        assert vlm_csv.exists()

        # 4. Test summarize.py merging 3 rater CSVs + VLM CSV + runs/
        sum_res = summarize_experiments(
            runs_dir=runs_dir,
            mapping_path=mapping_path,
            rubric_csvs=rater_csvs,
            vlm_csv=vlm_csv,
            out_dir=reports_dir,
            merge_rubric_out=merged_csv,
            repo_root=tmp,
        )
        assert sum_res["total_experiments"] == n_exps
        assert sum_res["human_rubric_rows"] == n_exps * 3
        assert sum_res["vlm_rubric_rows"] == n_exps
        assert merged_csv.exists()

        md_text = (reports_dir / "summary_report.md").read_text(encoding="utf-8")
        tex_text = (reports_dir / "tables.tex").read_text(encoding="utf-8")
        showcase_text = (reports_dir / "repair_showcase.html").read_text(encoding="utf-8")
        metrics = json.loads((reports_dir / "summary_metrics.json").read_text(encoding="utf-8"))

        assert "## 1. Main Task Results" in md_text
        assert "## 2. Held-out Generalization Results" in md_text
        assert "## 3. Round-by-Round Repair Progression" in md_text
        assert "## 4. Inter-Rater Reliability" in md_text
        assert "## 5. VLM-as-a-Judge vs. Human Blind Scores" in md_text
        assert "\\begin{table*}" in tex_text
        assert "\\label{tab:a1-heldout}" in tex_text
        assert "Round 1 (Initial)" in showcase_text
        assert metrics["inter_rater_reliability"]["n_raters"] == 3
        assert metrics["inter_rater_reliability"]["dimensions"]["total"]["krippendorff_alpha"] > 0.85

        print("ALL MODULE D SELF-TESTS PASSED!")
        print("\n--- Sample Markdown Output Preview ---")
        print(md_text)


if __name__ == "__main__":
    run_self_test()
