"""Module D: De-blind rubric scores, aggregate runs/**/{trace,eval}.json, and generate
cross-model / cross-condition summary tables (Markdown, LaTeX, JSON) plus a visual
before/after repair comparison gallery (HTML).

Usage:
    python -m analysis.summarize
    python -m analysis.summarize --runs-dir runs --rubric-csv analysis/rubric_scores.csv
    python -m analysis.summarize --rubric-csv a.csv b.csv c.csv --vlm-csv analysis/vlm_scores.csv

Conforms strictly to A1_项目统一框架与开发规范.pdf Sections 3.1-3.3 and 4.4.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from analysis.rubric import (
    CONDITION_ORDER,
    RUBRIC_FIELDS,
    RubricRow,
    compute_inter_rater_metrics,
    compute_vlm_human_correlation,
    load_rubric_csv,
    mean,
    parse_exp_id,
    sample_std,
    write_rubric_csv,
)

ROUND_DIR_RE = re.compile(r"^round_(\d+)$")


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _discover_rounds(exp_dir: Path) -> List[Tuple[int, Path]]:
    rounds: List[Tuple[int, Path]] = []
    for child in exp_dir.iterdir():
        if not child.is_dir():
            continue
        m = ROUND_DIR_RE.match(child.name)
        if m:
            rounds.append((int(m.group(1)), child))
    rounds.sort(key=lambda item: item[0])
    return rounds


def _fmt_pct(val: Optional[float]) -> str:
    return "—" if val is None else f"{val * 100:.1f}%"


def _fmt_float(val: Optional[float], digits: int = 2) -> str:
    return "—" if val is None else f"{val:.{digits}f}"


def _fmt_int(val: Optional[float]) -> str:
    return "—" if val is None else f"{val:,.0f}"


def _fmt_usd(val: Optional[float]) -> str:
    return "—" if val is None else f"${val:.4f}"


def _cond_sort_key(condition: str) -> Tuple[int, str]:
    try:
        return (CONDITION_ORDER.index(condition), condition)
    except ValueError:
        return (len(CONDITION_ORDER), condition)


def _resolve_contact_sheet(round_dir: Path, eval_data: Optional[Dict[str, Any]], repo_root: Path) -> Optional[Path]:
    shots = (eval_data or {}).get("screenshots") or {}
    for key in ("contact_sheet", "phase_0", "view_side", "view_front"):
        rel = shots.get(key)
        if rel:
            cand = Path(rel)
            if cand.is_absolute() and cand.exists():
                return cand
            for base in (round_dir, round_dir.parent, repo_root):
                p = base / cand
                if p.exists():
                    return p
        direct = round_dir / "shots" / f"{key}.png"
        if direct.exists():
            return direct
    return None


def _collect_experiments(
    runs_dir: Path,
    blind_map_by_exp_round: Dict[Tuple[str, int], str],
    human_by_blind_id: Dict[str, List[RubricRow]],
    vlm_by_blind_id: Dict[str, List[RubricRow]],
    repo_root: Path,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if not runs_dir.exists():
        return records

    for exp_dir in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
        rounds = _discover_rounds(exp_dir)
        if not rounds:
            continue

        trace = _read_json(exp_dir / "trace.json") or {}
        inferred = parse_exp_id(exp_dir.name)
        model = str(trace.get("model") or inferred["model"])
        condition = str(trace.get("condition") or inferred["condition"])
        task_id = str(trace.get("task_id") or inferred["task_id"])
        seed = trace.get("seed", inferred["seed"])
        budget_calls = trace.get("budget_calls")

        round_records: List[Dict[str, Any]] = []
        trace_rounds_by_idx: Dict[int, Dict[str, Any]] = {}
        for tr in trace.get("rounds") or []:
            if isinstance(tr, dict) and isinstance(tr.get("round_idx"), int):
                trace_rounds_by_idx[tr["round_idx"]] = tr

        for r_idx, r_dir in rounds:
            ev = _read_json(r_dir / "eval.json") or {}
            tr = trace_rounds_by_idx.get(r_idx, {})
            static_ok = bool((ev.get("static_checks") or {}).get("passed", False))
            rt = ev.get("runtime") or {}
            launch_ok = bool(rt.get("launch_success", tr.get("launch_success", False)))
            animating = bool(rt.get("is_animating", False))
            err_count = (
                len(rt.get("console_errors") or [])
                + len(rt.get("page_errors") or [])
                + len(rt.get("network_errors") or [])
            )
            inter = ev.get("interaction") or {}
            inter_rate = inter.get("success_rate")
            if inter_rate is None:
                inter_rate = tr.get("interaction_success_rate", 0.0)
            inter_rate_f = float(inter_rate) if launch_ok and inter_rate is not None else 0.0

            blind_id = blind_map_by_exp_round.get((exp_dir.name, r_idx))
            h_rows = human_by_blind_id.get(blind_id, []) if blind_id else []
            v_rows = vlm_by_blind_id.get(blind_id, []) if blind_id else []

            human_scores: Dict[str, Optional[float]] = {}
            for dim in list(RUBRIC_FIELDS) + ["total"]:
                human_scores[dim] = mean([float(r.score_for(dim)) for r in h_rows])

            vlm_scores: Dict[str, Optional[float]] = {}
            for dim in list(RUBRIC_FIELDS) + ["total"]:
                vlm_scores[dim] = mean([float(r.score_for(dim)) for r in v_rows])

            img_path = _resolve_contact_sheet(r_dir, ev, repo_root)

            round_records.append(
                {
                    "round_idx": r_idx,
                    "static_valid": static_ok,
                    "launch_success": launch_ok,
                    "is_animating": animating,
                    "error_count": err_count,
                    "interaction_rate": inter_rate_f,
                    "feedback_summary": ev.get("feedback_summary", ""),
                    "blind_id": blind_id,
                    "n_human_raters": len(h_rows),
                    "human_scores": human_scores,
                    "vlm_scores": vlm_scores,
                    "image_path": str(img_path) if img_path else None,
                    "tokens": tr.get("total_tokens"),
                    "cost_usd": tr.get("estimated_cost_usd"),
                    "latency_sec": tr.get("api_latency_sec"),
                }
            )

        summary = trace.get("summary") or {}
        final_idx = summary.get("final_round")
        final_rec = next(
            (rr for rr in round_records if rr["round_idx"] == final_idx),
            round_records[-1],
        )

        # Aggregate cost & token totals from trace.summary or sum of rounds
        total_calls = summary.get("total_calls")
        if total_calls is None:
            total_calls = len(trace.get("rounds") or round_records)

        total_tokens = summary.get("total_tokens")
        if total_tokens is None:
            toks = [rr["tokens"] for rr in round_records if rr["tokens"] is not None]
            total_tokens = sum(toks) if toks else None

        total_cost = summary.get("total_cost_usd")
        if total_cost is None:
            costs = [rr["cost_usd"] for rr in round_records if rr["cost_usd"] is not None]
            total_cost = sum(costs) if costs else None

        total_wall = summary.get("total_wall_clock_sec")
        if total_wall is None:
            lats = [rr["latency_sec"] for rr in round_records if rr["latency_sec"] is not None]
            total_wall = sum(lats) if lats else None

        records.append(
            {
                "exp_id": exp_dir.name,
                "model": model,
                "condition": condition,
                "task_id": task_id,
                "seed": seed,
                "budget_calls": budget_calls,
                "total_calls": total_calls,
                "total_tokens": total_tokens,
                "total_cost_usd": total_cost,
                "total_wall_clock_sec": total_wall,
                "final_round": final_rec["round_idx"],
                "final": final_rec,
                "rounds": round_records,
            }
        )

    return records


def _aggregate_group(exps: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(exps)
    static_ok = sum(1 for e in exps if e["final"]["static_valid"])
    launches = sum(1 for e in exps if e["final"]["launch_success"])
    animating = sum(1 for e in exps if e["final"]["is_animating"])
    inter_vals = [float(e["final"]["interaction_rate"]) for e in exps]

    rubric_means: Dict[str, Optional[float]] = {}
    rubric_stds: Dict[str, Optional[float]] = {}
    for dim in list(RUBRIC_FIELDS) + ["total"]:
        vals = [
            float(e["final"]["human_scores"][dim])
            for e in exps
            if e["final"]["human_scores"].get(dim) is not None
        ]
        rubric_means[dim] = mean(vals)
        rubric_stds[dim] = sample_std(vals)

    vlm_total_vals = [
        float(e["final"]["vlm_scores"]["total"])
        for e in exps
        if e["final"]["vlm_scores"].get("total") is not None
    ]

    calls = [float(e["total_calls"]) for e in exps if e["total_calls"] is not None]
    tokens = [float(e["total_tokens"]) for e in exps if e["total_tokens"] is not None]
    costs = [float(e["total_cost_usd"]) for e in exps if e["total_cost_usd"] is not None]
    walls = [float(e["total_wall_clock_sec"]) for e in exps if e["total_wall_clock_sec"] is not None]

    total_cost_sum = sum(costs) if costs else None
    cost_per_success = (
        (total_cost_sum / launches)
        if (total_cost_sum is not None and launches > 0)
        else None
    )

    return {
        "n": n,
        "static_valid_rate": static_ok / n if n else None,
        "launch_success_rate": launches / n if n else None,
        "launches": launches,
        "animating_rate": animating / n if n else None,
        "interaction_rate_mean": mean(inter_vals),
        "rubric_mean": rubric_means,
        "rubric_std": rubric_stds,
        "vlm_total_mean": mean(vlm_total_vals),
        "avg_calls": mean(calls),
        "avg_tokens": mean(tokens),
        "avg_cost_usd": mean(costs),
        "cost_per_success_usd": cost_per_success,
        "avg_wall_clock_sec": mean(walls),
    }


def _aggregate_by_model_condition(
    exps: Sequence[Dict[str, Any]],
) -> List[Tuple[str, str, Dict[str, Any]]]:
    buckets: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for e in exps:
        buckets[(e["model"], e["condition"])].append(e)
    keys = sorted(buckets.keys(), key=lambda mc: (mc[0], _cond_sort_key(mc[1])))
    return [(m, c, _aggregate_group(buckets[(m, c)])) for m, c in keys]


def _aggregate_by_task_model_condition(
    exps: Sequence[Dict[str, Any]],
) -> List[Tuple[str, str, str, Dict[str, Any]]]:
    buckets: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for e in exps:
        buckets[(e["task_id"], e["model"], e["condition"])].append(e)
    keys = sorted(buckets.keys(), key=lambda tmc: (tmc[0], tmc[1], _cond_sort_key(tmc[2])))
    return [(t, m, c, _aggregate_group(buckets[(t, m, c)])) for t, m, c in keys]


def _aggregate_round_progression(exps: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    for e in exps:
        if len(e["rounds"]) < 2:
            continue
        for rr in e["rounds"]:
            buckets[(e["model"], e["condition"], rr["round_idx"])].append(rr)

    rows: List[Dict[str, Any]] = []
    for (m, c, r_idx) in sorted(
        buckets.keys(), key=lambda x: (x[0], _cond_sort_key(x[1]), x[2])
    ):
        items = buckets[(m, c, r_idx)]
        n = len(items)
        rows.append(
            {
                "model": m,
                "condition": c,
                "round_idx": r_idx,
                "n": n,
                "launch_success_rate": sum(1 for x in items if x["launch_success"]) / n,
                "animating_rate": sum(1 for x in items if x["is_animating"]) / n,
                "interaction_rate_mean": mean([x["interaction_rate"] for x in items]),
                "avg_errors": mean([float(x["error_count"]) for x in items]),
            }
        )
    return rows


def _render_markdown_report(
    main_rows: List[Tuple[str, str, Dict[str, Any]]],
    heldout_rows: List[Tuple[str, str, str, Dict[str, Any]]],
    progression_rows: List[Dict[str, Any]],
    irr: Optional[Dict[str, Any]],
    vlm_corr: Optional[Dict[str, Any]],
    total_exps: int,
) -> str:
    now_str = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: List[str] = [
        "# A1 Pelican-on-a-Bicycle 3D Harness — Experimental Summary Report",
        "",
        f"- Generated at: `{now_str}`",
        f"- Total experiment runs analyzed: `{total_exps}`",
        "",
        "## 1. Main Task Results (`main_pelican`)",
        "",
    ]

    if main_rows:
        lines.append(
            "| Model | Condition | N | Static % | Launch % | Anim % | Interact % | "
            "Blind Total (0–8) | Recog | Vehic | Coord | Visual | Avg Calls | Avg Tokens | Avg Cost | Cost/Success | Wall (s) |"
        )
        lines.append(
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
        )
        for m, c, g in main_rows:
            rm = g["rubric_mean"]
            rs = g["rubric_std"]
            tot_str = (
                f"{rm['total']:.2f} ± {rs['total']:.2f}"
                if (rm["total"] is not None and rs["total"] is not None)
                else _fmt_float(rm["total"])
            )
            lines.append(
                f"| `{m}` | `{c}` | {g['n']} | {_fmt_pct(g['static_valid_rate'])} | "
                f"{_fmt_pct(g['launch_success_rate'])} | {_fmt_pct(g['animating_rate'])} | "
                f"{_fmt_pct(g['interaction_rate_mean'])} | {tot_str} | "
                f"{_fmt_float(rm['recognizability'])} | {_fmt_float(rm['vehicle_structure'])} | "
                f"{_fmt_float(rm['coordination'])} | {_fmt_float(rm['visual_quality'])} | "
                f"{_fmt_float(g['avg_calls'], 1)} | {_fmt_int(g['avg_tokens'])} | "
                f"{_fmt_usd(g['avg_cost_usd'])} | {_fmt_usd(g['cost_per_success_usd'])} | "
                f"{_fmt_float(g['avg_wall_clock_sec'], 1)} |"
            )
    else:
        lines.append("_No `main_pelican` runs found yet._")

    lines += ["", "## 2. Held-out Generalization Results", ""]
    if heldout_rows:
        lines.append(
            "| Task | Model | Condition | N | Launch % | Interact % | Blind Total (0–8) | Avg Calls | Avg Tokens | Cost/Success |"
        )
        lines.append("| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for t, m, c, g in heldout_rows:
            lines.append(
                f"| `{t}` | `{m}` | `{c}` | {g['n']} | {_fmt_pct(g['launch_success_rate'])} | "
                f"{_fmt_pct(g['interaction_rate_mean'])} | {_fmt_float(g['rubric_mean']['total'])} | "
                f"{_fmt_float(g['avg_calls'], 1)} | {_fmt_int(g['avg_tokens'])} | {_fmt_usd(g['cost_per_success_usd'])} |"
            )
    else:
        lines.append("_No held-out task runs found yet._")

    lines += ["", "## 3. Round-by-Round Repair Progression", ""]
    if progression_rows:
        lines.append("| Model | Condition | Round | N | Launch % | Anim % | Interact % | Avg Errors |")
        lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
        for r in progression_rows:
            lines.append(
                f"| `{r['model']}` | `{r['condition']}` | R{r['round_idx']} | {r['n']} | "
                f"{_fmt_pct(r['launch_success_rate'])} | {_fmt_pct(r['animating_rate'])} | "
                f"{_fmt_pct(r['interaction_rate_mean'])} | {_fmt_float(r['avg_errors'], 2)} |"
            )
    else:
        lines.append("_No multi-round runs found yet._")

    lines += ["", "## 4. Inter-Rater Reliability (Human Blind Rubric)", ""]
    if irr and irr.get("n_items_multi_rated", 0) > 0:
        lines.append(
            f"- Raters (`{irr['n_raters']}`): {', '.join(f'`{r}`' for r in irr['raters'])}"
        )
        lines.append(
            f"- Multi-rated blind items: `{irr['n_items_multi_rated']}` / `{irr['n_items_total']}`"
        )
        lines.append("")
        lines.append(
            "| Dimension | Pairs | Exact Agree | Within-1 Agree | Pairwise MAD | Item-Mean MAD | Krippendorff's α (ordinal) |"
        )
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
        for dim in list(RUBRIC_FIELDS) + ["total"]:
            d = irr["dimensions"][dim]
            lines.append(
                f"| `{dim}` | {d['n_pairs']} | {_fmt_pct(d['exact_agreement'])} | "
                f"{_fmt_pct(d['within_1_agreement'])} | {_fmt_float(d['pairwise_mad'], 3)} | "
                f"{_fmt_float(d['mean_abs_dev_from_item_mean'], 3)} | {_fmt_float(d['krippendorff_alpha'], 3)} |"
            )
    else:
        lines.append("_Requires at least 2 human raters scoring overlapping `blind_id` items in `rubric_scores.csv`._")

    lines += ["", "## 5. VLM-as-a-Judge vs. Human Blind Scores", ""]
    if vlm_corr and vlm_corr.get("n_shared_items", 0) >= 2:
        lines.append(
            f"- Shared blind items: `{vlm_corr['n_shared_items']}` | VLM judge(s): {', '.join(f'`{r}`' for r in vlm_corr['vlm_raters'])}"
        )
        lines.append("")
        lines.append("| Dimension | N | Pearson r | Spearman ρ | MAE | VLM − Human Bias |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
        for dim in list(RUBRIC_FIELDS) + ["total"]:
            d = vlm_corr["dimensions"][dim]
            lines.append(
                f"| `{dim}` | {d['n_shared']} | {_fmt_float(d['pearson_r'], 3)} | "
                f"{_fmt_float(d['spearman_rho'], 3)} | {_fmt_float(d['mae'], 3)} | "
                f"{_fmt_float(d['vlm_minus_human_bias'], 3)} |"
            )
    else:
        lines.append("_Optional: run `python -m analysis.vlm_judge` and re-run `summarize.py` to populate._")

    lines.append("")
    return "\n".join(lines)


def _tex_escape(text: str) -> str:
    return (
        text.replace("\\", "\\textbackslash{}")
        .replace("_", "\\_")
        .replace("%", "\\%")
        .replace("$", "\\$")
        .replace("&", "\\&")
    )


def _render_latex_tables(
    main_rows: List[Tuple[str, str, Dict[str, Any]]],
    heldout_rows: List[Tuple[str, str, str, Dict[str, Any]]],
    irr: Optional[Dict[str, Any]],
) -> str:
    parts: List[str] = [
        "% Auto-generated by analysis/summarize.py — requires \\usepackage{booktabs}",
        "",
        "\\begin{table*}[t]",
        "\\centering",
        "\\small",
        "\\caption{Main Task (\\texttt{main\\_pelican}) results across models and matched-budget conditions.}",
        "\\label{tab:a1-main-results}",
        "\\begin{tabular}{llccccccc}",
        "\\toprule",
        "Model & Condition & $N$ & Launch (\\%) & Interact (\\%) & Blind Rubric (0--8) & Avg Calls & Avg Tokens & Cost/Success (\\$) \\\\",
        "\\midrule",
    ]
    for m, c, g in main_rows:
        launch_s = "--" if g["launch_success_rate"] is None else f"{g['launch_success_rate']*100:.1f}"
        inter_s = "--" if g["interaction_rate_mean"] is None else f"{g['interaction_rate_mean']*100:.1f}"
        rub_s = "--" if g["rubric_mean"]["total"] is None else f"{g['rubric_mean']['total']:.2f}"
        calls_s = "--" if g["avg_calls"] is None else f"{g['avg_calls']:.1f}"
        tok_s = "--" if g["avg_tokens"] is None else f"{g['avg_tokens']:,.0f}"
        cps_s = "--" if g["cost_per_success_usd"] is None else f"{g['cost_per_success_usd']:.4f}"
        parts.append(
            f"{_tex_escape(m)} & \\texttt{{{_tex_escape(c)}}} & {g['n']} & "
            f"{launch_s} & {inter_s} & {rub_s} & {calls_s} & {tok_s} & {cps_s} \\\\"
        )
    parts += ["\\bottomrule", "\\end{tabular}", "\\end{table*}", ""]

    if heldout_rows:
        parts += [
            "\\begin{table}[t]",
            "\\centering",
            "\\small",
            "\\caption{Held-out animal/vehicle generalization results.}",
            "\\label{tab:a1-heldout}",
            "\\begin{tabular}{lllcccc}",
            "\\toprule",
            "Task & Model & Condition & $N$ & Launch (\\%) & Interact (\\%) & Rubric (0--8) \\\\",
            "\\midrule",
        ]
        for t, m, c, g in heldout_rows:
            launch_s = "--" if g["launch_success_rate"] is None else f"{g['launch_success_rate']*100:.1f}"
            inter_s = "--" if g["interaction_rate_mean"] is None else f"{g['interaction_rate_mean']*100:.1f}"
            rub_s = "--" if g["rubric_mean"]["total"] is None else f"{g['rubric_mean']['total']:.2f}"
            parts.append(
                f"\\texttt{{{_tex_escape(t)}}} & {_tex_escape(m)} & \\texttt{{{_tex_escape(c)}}} & "
                f"{g['n']} & {launch_s} & {inter_s} & {rub_s} \\\\"
            )
        parts += ["\\bottomrule", "\\end{tabular}", "\\end{table}", ""]

    if irr and irr.get("n_items_multi_rated", 0) > 0:
        parts += [
            "\\begin{table}[t]",
            "\\centering",
            "\\small",
            "\\caption{Inter-rater reliability across human blind evaluators.}",
            "\\label{tab:a1-irr}",
            "\\begin{tabular}{lcccc}",
            "\\toprule",
            "Dimension & Exact (\\%) & Within-1 (\\%) & Pairwise MAD & Krippendorff's $\\alpha$ \\\\",
            "\\midrule",
        ]
        for dim in list(RUBRIC_FIELDS) + ["total"]:
            d = irr["dimensions"][dim]
            ex = "--" if d["exact_agreement"] is None else f"{d['exact_agreement']*100:.1f}"
            w1 = "--" if d["within_1_agreement"] is None else f"{d['within_1_agreement']*100:.1f}"
            mad = "--" if d["pairwise_mad"] is None else f"{d['pairwise_mad']:.3f}"
            alp = "--" if d["krippendorff_alpha"] is None else f"{d['krippendorff_alpha']:.3f}"
            parts.append(f"\\texttt{{{_tex_escape(dim)}}} & {ex} & {w1} & {mad} & {alp} \\\\")
        parts += ["\\bottomrule", "\\end{tabular}", "\\end{table}", ""]

    return "\n".join(parts)


def _render_repair_showcase_html(exps: Sequence[Dict[str, Any]], out_html: Path) -> str:
    """Build an HTML gallery comparing Round 1 vs Final Round for every multi-round experiment."""
    cards: List[str] = []
    out_dir = out_html.parent.resolve()

    for e in exps:
        if len(e["rounds"]) < 2:
            continue
        r1 = e["rounds"][0]
        rf = e["final"]

        def rel_img(p_str: Optional[str]) -> Optional[str]:
            if not p_str:
                return None
            p = Path(p_str).resolve()
            if not p.exists():
                return None
            return os.path.relpath(p, start=out_dir).replace("\\", "/")

        img1 = rel_img(r1.get("image_path"))
        imgf = rel_img(rf.get("image_path"))
        rub_f = rf["human_scores"].get("total")
        rub_str = f"{rub_f:.2f} / 8" if rub_f is not None else "—"

        def img_tag(src: Optional[str], alt: str) -> str:
            if src:
                return f'<img src="{html_lib.escape(src)}" alt="{html_lib.escape(alt)}" />'
            return '<div class="empty">No screenshot (launch/render failed)</div>'

        cards.append(
            f"""
            <article class="card">
              <div class="card-head">
                <strong>{html_lib.escape(e['exp_id'])}</strong>
                <span>Model: <code>{html_lib.escape(e['model'])}</code> · Condition: <code>{html_lib.escape(e['condition'])}</code> · Task: <code>{html_lib.escape(e['task_id'])}</code> · Final Blind Score: <b>{rub_str}</b></span>
              </div>
              <div class="grid">
                <div class="col">
                  <div class="sub">Round {r1['round_idx']} (Initial) — Launch: <b>{r1['launch_success']}</b> · Interact: <b>{r1['interaction_rate']*100:.0f}%</b> · Errors: <b>{r1['error_count']}</b></div>
                  {img_tag(img1, e['exp_id'] + ' R1')}
                  <p class="fb">{html_lib.escape(r1.get('feedback_summary') or '')}</p>
                </div>
                <div class="col">
                  <div class="sub">Round {rf['round_idx']} (Final) — Launch: <b>{rf['launch_success']}</b> · Interact: <b>{rf['interaction_rate']*100:.0f}%</b> · Errors: <b>{rf['error_count']}</b></div>
                  {img_tag(imgf, e['exp_id'] + ' Final')}
                  <p class="fb">{html_lib.escape(rf.get('feedback_summary') or '')}</p>
                </div>
              </div>
            </article>
            """
        )

    body = "\n".join(cards) if cards else "<p>No multi-round repair experiments found yet.</p>"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <title>A1 Repair Showcase — Round 1 vs Final Round</title>
  <style>
    body {{ margin: 0; padding: 24px; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; background: #f8fafc; color: #0f172a; }}
    h1 {{ margin: 0 0 18px; font-size: 20px; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; margin-bottom: 18px; }}
    .card-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; margin-bottom: 10px; font-size: 13px; }}
    .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
    @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
    .col {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; background: #f8fafc; }}
    .sub {{ font-size: 12.5px; margin-bottom: 8px; color: #334155; }}
    img {{ width: 100%; border-radius: 6px; display: block; background: #0f172a; }}
    .empty {{ height: 220px; display: flex; align-items: center; justify-content: center; background: #1e293b; color: #cbd5e1; border-radius: 6px; font-size: 13px; }}
    .fb {{ font-size: 12px; color: #475569; margin: 8px 0 0; }}
  </style>
</head>
<body>
  <h1>A1 迭代修复前后对比画廊（Round 1 vs. Final Round）</h1>
  {body}
</body>
</html>
"""


def summarize_experiments(
    runs_dir: Path,
    mapping_path: Optional[Path],
    rubric_csvs: Sequence[Path],
    vlm_csv: Optional[Path],
    out_dir: Path,
    merge_rubric_out: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    repo_root = repo_root or Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load de-blinding mapping if present
    blind_map_by_exp_round: Dict[Tuple[str, int], str] = {}
    if mapping_path and mapping_path.exists():
        mapping_data = _read_json(mapping_path) or {}
        for item in mapping_data.get("items") or []:
            bid = item.get("blind_id")
            eid = item.get("exp_id")
            ridx = item.get("round_idx")
            if isinstance(bid, str) and isinstance(eid, str) and isinstance(ridx, int):
                blind_map_by_exp_round[(eid, ridx)] = bid

    # 2. Load human rubric rows (optionally save merged CSV)
    human_rows = load_rubric_csv(rubric_csvs)
    if merge_rubric_out and human_rows:
        write_rubric_csv(merge_rubric_out, human_rows)

    human_by_blind_id: Dict[str, List[RubricRow]] = defaultdict(list)
    for row in human_rows:
        human_by_blind_id[row.blind_id].append(row)

    # 3. Load optional VLM judge rows
    vlm_rows = load_rubric_csv([vlm_csv]) if (vlm_csv and vlm_csv.exists()) else []
    vlm_by_blind_id: Dict[str, List[RubricRow]] = defaultdict(list)
    for row in vlm_rows:
        vlm_by_blind_id[row.blind_id].append(row)

    # 4. Collect experiment runs
    exps = _collect_experiments(
        runs_dir=runs_dir,
        blind_map_by_exp_round=blind_map_by_exp_round,
        human_by_blind_id=human_by_blind_id,
        vlm_by_blind_id=vlm_by_blind_id,
        repo_root=repo_root,
    )

    main_exps = [e for e in exps if e["task_id"] == "main_pelican"]
    heldout_exps = [e for e in exps if e["task_id"] != "main_pelican"]

    main_rows = _aggregate_by_model_condition(main_exps)
    heldout_rows = _aggregate_by_task_model_condition(heldout_exps)
    progression_rows = _aggregate_round_progression(exps)
    irr = compute_inter_rater_metrics(human_rows) if human_rows else None
    vlm_corr = (
        compute_vlm_human_correlation(human_rows, vlm_rows)
        if (human_rows and vlm_rows)
        else None
    )

    # 5. Write Markdown, LaTeX, HTML showcase, and JSON outputs
    md_path = out_dir / "summary_report.md"
    tex_path = out_dir / "tables.tex"
    html_path = out_dir / "repair_showcase.html"
    json_path = out_dir / "summary_metrics.json"

    md_path.write_text(
        _render_markdown_report(
            main_rows=main_rows,
            heldout_rows=heldout_rows,
            progression_rows=progression_rows,
            irr=irr,
            vlm_corr=vlm_corr,
            total_exps=len(exps),
        ),
        encoding="utf-8",
    )
    tex_path.write_text(
        _render_latex_tables(main_rows=main_rows, heldout_rows=heldout_rows, irr=irr),
        encoding="utf-8",
    )
    html_path.write_text(
        _render_repair_showcase_html(exps=exps, out_html=html_path),
        encoding="utf-8",
    )

    metrics_payload = {
        "schema_version": "1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_experiments": len(exps),
        "main_results": [
            {"model": m, "condition": c, **g} for m, c, g in main_rows
        ],
        "heldout_results": [
            {"task_id": t, "model": m, "condition": c, **g} for t, m, c, g in heldout_rows
        ],
        "round_progression": progression_rows,
        "inter_rater_reliability": irr,
        "vlm_human_correlation": vlm_corr,
    }
    json_path.write_text(
        json.dumps(metrics_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "total_experiments": len(exps),
        "human_rubric_rows": len(human_rows),
        "vlm_rubric_rows": len(vlm_rows),
        "summary_md": str(md_path),
        "tables_tex": str(tex_path),
        "repair_showcase_html": str(html_path),
        "summary_json": str(json_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Aggregate runs/**/{trace,eval}.json and blind rubric scores into final report tables."
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument("--mapping", type=Path, default=Path("analysis/blind_mapping.json"))
    parser.add_argument(
        "--rubric-csv",
        type=Path,
        nargs="+",
        default=[Path("analysis/rubric_scores.csv")],
        help="One or more human rubric CSV files (merged automatically).",
    )
    parser.add_argument(
        "--merge-rubric-out",
        type=Path,
        default=None,
        help="Optional path to save merged human rubric CSV (e.g. analysis/rubric_scores.csv).",
    )
    parser.add_argument("--vlm-csv", type=Path, default=Path("analysis/vlm_scores.csv"))
    parser.add_argument("--out-dir", type=Path, default=Path("analysis/reports"))
    args = parser.parse_args()

    res = summarize_experiments(
        runs_dir=args.runs_dir,
        mapping_path=args.mapping,
        rubric_csvs=args.rubric_csv,
        vlm_csv=args.vlm_csv,
        out_dir=args.out_dir,
        merge_rubric_out=args.merge_rubric_out,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
