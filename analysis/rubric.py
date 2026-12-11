"""Shared rubric definitions, schema helpers, and pure-Python statistical metrics for Module D.

Conforms strictly to A1_项目统一框架与开发规范.pdf Sections 3.3 and 4.4.
Works with Python 3.9+ standard library only (no NumPy/SciPy required).
"""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

RUBRIC_FIELDS: Tuple[str, ...] = (
    "recognizability",
    "vehicle_structure",
    "coordination",
    "visual_quality",
)

RUBRIC_CSV_COLUMNS: Tuple[str, ...] = (
    "blind_id",
    "rater_id",
    "recognizability",
    "vehicle_structure",
    "coordination",
    "visual_quality",
    "notes",
)

RUBRIC_SPEC: List[Dict[str, Any]] = [
    {
        "key": "recognizability",
        "title_zh": "1. 主体辨识度",
        "title_en": "Subject Recognizability",
        "levels": {
            0: "黑屏、报错或完全看不出是什么动物。",
            1: "大致能猜出是鹈鹕/目标动物，但比例失调或缺少核心特征（如长喙/喉囊）。",
            2: "一眼可认出目标动物，轮廓、特征部位与朝向自然清晰。",
        },
        "levels_en": {
            0: "Blank/broken render or unrecognizable animal.",
            1: "Roughly recognizable as the target animal, but proportions are awkward or key anatomy (e.g., long beak/pouch) is missing.",
            2: "Immediately recognizable target animal with clear silhouette, defining features, and natural orientation.",
        },
    },
    {
        "key": "vehicle_structure",
        "title_zh": "2. 载具结构完整性",
        "title_en": "Vehicle Structure Integrity",
        "levels": {
            0: "没有载具或仅剩散乱几何体。",
            1: "有基本车轮与车架，但存在部件悬空、缺失踏板/车把等明显破损。",
            2: "车轮、车架、车把、座椅、踏板/曲柄结构完整且连接合理。",
        },
        "levels_en": {
            0: "No vehicle present or only disconnected geometric primitives.",
            1: "Basic wheels and frame exist, but parts float or key components (pedals/handlebars) are missing.",
            2: "Complete, properly connected wheels, frame, handlebars, seat, and pedals/crank.",
        },
    },
    {
        "key": "coordination",
        "title_zh": "3. 运动与联动协调性",
        "title_en": "Motion & Kinematic Coordination",
        "levels": {
            0: "静止不动，或腿脚与踏板完全无关/严重穿模飞离。",
            1: "有蹬踏动画，但部分相位脚明显脱离踏板或轮子转动方向/节奏怪异。",
            2: "4 个相位下脚与踏板贴合良好、腿部弯曲自然、车轮与环境运动协调。",
        },
        "levels_en": {
            0: "Static scene, or legs/feet are completely detached from or severely clipping through pedals.",
            1: "Animation exists, but feet detach from pedals in some phases or wheel/motion rhythm looks inconsistent.",
            2: "Across all 4 phases, feet track pedals cleanly, leg articulation looks natural, and wheel/world motion is coherent.",
        },
    },
    {
        "key": "visual_quality",
        "title_zh": "4. 场景与视觉完成度",
        "title_en": "Scene & Visual Polish",
        "levels": {
            0: "画面杂乱、光照严重过曝/全黑或视角截断主体。",
            1: "光照与配色可用，但构图偏硬或背景过于简陋。",
            2: "构图居中、光影立体、具备合理 3D 环境层次与良好观感。",
        },
        "levels_en": {
            0: "Cluttered, severely overexposed/dark lighting, or camera cuts off the subject.",
            1: "Usable lighting and colors, but stiff framing or overly bare environment.",
            2: "Well-centered framing, dimensional lighting, rich 3D environment, and polished overall presentation.",
        },
    },
]

CONDITION_ORDER: Tuple[str, ...] = (
    "oneshot",
    "independent_b3",
    "repair_err_only",
    "repair_visual",
)


@dataclass
class RubricRow:
    blind_id: str
    rater_id: str
    recognizability: int
    vehicle_structure: int
    coordination: int
    visual_quality: int
    notes: str = ""

    @property
    def total(self) -> int:
        return (
            self.recognizability
            + self.vehicle_structure
            + self.coordination
            + self.visual_quality
        )

    def score_for(self, field: str) -> int:
        if field == "total":
            return self.total
        return int(getattr(self, field))

    def to_csv_dict(self) -> Dict[str, Any]:
        return {
            "blind_id": self.blind_id,
            "rater_id": self.rater_id,
            "recognizability": self.recognizability,
            "vehicle_structure": self.vehicle_structure,
            "coordination": self.coordination,
            "visual_quality": self.visual_quality,
            "notes": self.notes,
        }


def parse_exp_id(exp_id: str) -> Dict[str, Any]:
    """Parse canonical exp_id '<model>__<condition>__<task>__s<seed>' into metadata."""
    parts = exp_id.split("__")
    if len(parts) >= 4:
        model = parts[0]
        condition = parts[1]
        seed_raw = parts[-1]
        task_id = "__".join(parts[2:-1])
        m = re.fullmatch(r"s?(\d+)", seed_raw)
        seed: Any = int(m.group(1)) if m else seed_raw
        return {
            "model": model,
            "condition": condition,
            "task_id": task_id,
            "seed": seed,
        }
    return {
        "model": "unknown",
        "condition": "unknown",
        "task_id": exp_id,
        "seed": 0,
    }


def load_rubric_csv(paths: Sequence[Path]) -> List[RubricRow]:
    """Load and validate one or more rubric CSV files conforming to Section 3.3."""
    rows: List[RubricRow] = []
    seen_keys: Dict[Tuple[str, str], int] = {}

    for path in paths:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                continue
            missing = [c for c in RUBRIC_CSV_COLUMNS if c not in reader.fieldnames]
            if missing:
                raise ValueError(
                    f"CSV {path} missing required columns: {missing}. "
                    f"Expected: {list(RUBRIC_CSV_COLUMNS)}"
                )
            for line_no, raw in enumerate(reader, start=2):
                blind_id = (raw.get("blind_id") or "").strip()
                rater_id = (raw.get("rater_id") or "").strip()
                if not blind_id or not rater_id:
                    continue
                scores: Dict[str, int] = {}
                incomplete = False
                for field in RUBRIC_FIELDS:
                    val_str = (raw.get(field) or "").strip()
                    if val_str == "":
                        incomplete = True
                        break
                    try:
                        val = int(val_str)
                    except ValueError as exc:
                        raise ValueError(
                            f"{path}:{line_no} invalid integer for {field!r}: {val_str!r}"
                        ) from exc
                    if val not in (0, 1, 2):
                        raise ValueError(
                            f"{path}:{line_no} score for {field!r} must be in {{0, 1, 2}}, got {val}"
                        )
                    scores[field] = val
                if incomplete:
                    continue

                row = RubricRow(
                    blind_id=blind_id,
                    rater_id=rater_id,
                    recognizability=scores["recognizability"],
                    vehicle_structure=scores["vehicle_structure"],
                    coordination=scores["coordination"],
                    visual_quality=scores["visual_quality"],
                    notes=(raw.get("notes") or "").strip(),
                )
                key = (blind_id, rater_id)
                if key in seen_keys:
                    # Latest duplicate wins
                    rows[seen_keys[key]] = row
                else:
                    seen_keys[key] = len(rows)
                    rows.append(row)
    return rows


def write_rubric_csv(path: Path, rows: Iterable[RubricRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(RUBRIC_CSV_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row.to_csv_dict())


# ---------------------------------------------------------------------------
# Pure-Python Statistical Functions
# ---------------------------------------------------------------------------

def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def sample_std(values: Sequence[float]) -> Optional[float]:
    n = len(values)
    if n < 2:
        return 0.0 if n == 1 else None
    mu = sum(values) / n
    var = sum((x - mu) ** 2 for x in values) / (n - 1)
    return math.sqrt(var)


def pearson_r(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mx) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - my) ** 2 for y in ys))
    if den_x == 0.0 or den_y == 0.0:
        return None
    return num / (den_x * den_y)


def _average_ranks(values: Sequence[float]) -> List[float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda kv: kv[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def spearman_rho(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    return pearson_r(_average_ranks(xs), _average_ranks(ys))


def krippendorff_alpha_ordinal(ratings_by_item: Sequence[Sequence[int]]) -> Optional[float]:
    """Compute Krippendorff's alpha for ordinal data (supports arbitrary/missing raters).

    Uses the standard ordinal difference metric:
      delta^2(c, k) = (sum_{g=c..k} n_g - (n_c + n_k)/2)^2   for c <= k
    """
    valid_units = [list(u) for u in ratings_by_item if len(u) >= 2]
    if not valid_units:
        return None

    # Value counts across all pairable units
    counts: Dict[int, int] = defaultdict(int)
    total_n = 0
    for unit in valid_units:
        for v in unit:
            counts[v] += 1
            total_n += 1

    categories = sorted(counts.keys())
    if len(categories) < 2:
        # Perfect agreement on a single constant category
        return 1.0

    cat_index = {c: idx for idx, c in enumerate(categories)}
    cat_counts = [counts[c] for c in categories]

    # Prefix sums for fast ordinal distance
    prefix = [0]
    for cnt in cat_counts:
        prefix.append(prefix[-1] + cnt)

    def ordinal_delta_sq(c1: int, c2: int) -> float:
        if c1 == c2:
            return 0.0
        i1 = cat_index[c1]
        i2 = cat_index[c2]
        lo, hi = (i1, i2) if i1 < i2 else (i2, i1)
        between_sum = prefix[hi + 1] - prefix[lo]
        d = between_sum - 0.5 * (cat_counts[lo] + cat_counts[hi])
        return d * d

    # Observed disagreement Do
    do_num = 0.0
    for unit in valid_units:
        m_u = len(unit)
        weight = 1.0 / (m_u - 1)
        for i in range(m_u):
            for j in range(m_u):
                if i != j:
                    do_num += weight * ordinal_delta_sq(unit[i], unit[j])
    do_val = do_num / total_n

    # Expected disagreement De
    de_num = 0.0
    for c1 in categories:
        for c2 in categories:
            if c1 != c2:
                de_num += counts[c1] * counts[c2] * ordinal_delta_sq(c1, c2)
    de_val = de_num / (total_n * (total_n - 1))

    if de_val == 0.0:
        return 1.0
    return 1.0 - (do_val / de_val)


def compute_inter_rater_metrics(rows: Sequence[RubricRow]) -> Dict[str, Any]:
    """Compute inter-rater agreement stats across all 4 dimensions and total score (0-8)."""
    by_item: Dict[str, List[RubricRow]] = defaultdict(list)
    raters = sorted({r.rater_id for r in rows})
    for r in rows:
        by_item[r.blind_id].append(r)

    multi_items = {k: v for k, v in by_item.items() if len(v) >= 2}
    dimensions = list(RUBRIC_FIELDS) + ["total"]
    dim_stats: Dict[str, Dict[str, Optional[float]]] = {}

    for dim in dimensions:
        pair_diffs: List[float] = []
        exact_hits = 0
        within1_hits = 0
        item_mad_values: List[float] = []
        alpha_units: List[List[int]] = []

        for unit_rows in multi_items.values():
            vals = [r.score_for(dim) for r in unit_rows]
            alpha_units.append(vals)
            mu = sum(vals) / len(vals)
            item_mad_values.append(sum(abs(v - mu) for v in vals) / len(vals))
            for i in range(len(vals)):
                for j in range(i + 1, len(vals)):
                    d = abs(vals[i] - vals[j])
                    pair_diffs.append(float(d))
                    if d == 0:
                        exact_hits += 1
                    if d <= 1:
                        within1_hits += 1

        n_pairs = len(pair_diffs)
        dim_stats[dim] = {
            "n_items": len(multi_items),
            "n_pairs": n_pairs,
            "exact_agreement": (exact_hits / n_pairs) if n_pairs else None,
            "within_1_agreement": (within1_hits / n_pairs) if n_pairs else None,
            "pairwise_mad": (sum(pair_diffs) / n_pairs) if n_pairs else None,
            "mean_abs_dev_from_item_mean": mean(item_mad_values),
            "krippendorff_alpha": krippendorff_alpha_ordinal(alpha_units),
        }

    return {
        "n_raters": len(raters),
        "raters": raters,
        "n_items_total": len(by_item),
        "n_items_multi_rated": len(multi_items),
        "dimensions": dim_stats,
    }


def compute_vlm_human_correlation(
    human_rows: Sequence[RubricRow],
    vlm_rows: Sequence[RubricRow],
) -> Dict[str, Any]:
    """Compare mean human blind scores against VLM scores across shared blind_ids."""
    human_by_id: Dict[str, List[RubricRow]] = defaultdict(list)
    for r in human_rows:
        human_by_id[r.blind_id].append(r)

    vlm_by_id: Dict[str, List[RubricRow]] = defaultdict(list)
    for r in vlm_rows:
        vlm_by_id[r.blind_id].append(r)

    shared_ids = sorted(set(human_by_id.keys()) & set(vlm_by_id.keys()))
    dimensions = list(RUBRIC_FIELDS) + ["total"]
    results: Dict[str, Dict[str, Optional[float]]] = {}

    for dim in dimensions:
        h_vals: List[float] = []
        v_vals: List[float] = []
        for bid in shared_ids:
            h_mean = sum(r.score_for(dim) for r in human_by_id[bid]) / len(human_by_id[bid])
            v_mean = sum(r.score_for(dim) for r in vlm_by_id[bid]) / len(vlm_by_id[bid])
            h_vals.append(h_mean)
            v_vals.append(v_mean)

        mae = (
            sum(abs(h - v) for h, v in zip(h_vals, v_vals)) / len(shared_ids)
            if shared_ids
            else None
        )
        bias = (
            sum(v - h for h, v in zip(h_vals, v_vals)) / len(shared_ids)
            if shared_ids
            else None
        )
        results[dim] = {
            "n_shared": len(shared_ids),
            "pearson_r": pearson_r(h_vals, v_vals),
            "spearman_rho": spearman_rho(h_vals, v_vals),
            "mae": mae,
            "vlm_minus_human_bias": bias,
        }

    return {
        "n_shared_items": len(shared_ids),
        "vlm_raters": sorted({r.rater_id for r in vlm_rows}),
        "dimensions": results,
    }
