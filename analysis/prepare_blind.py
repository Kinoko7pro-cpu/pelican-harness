"""Module D: Prepare anonymized blind evaluation pack from experiment runs.

Scans runs/<exp_id>/ for final-round (or all-round) contact_sheet.png artifacts,
shuffles them deterministically into BLIND_001 ... BLIND_NNN, writes the secret
de-blinding map to analysis/blind_mapping.json (gitignored), and generates:
  1. analysis/blind_pack/images/BLIND_XXX.png   (anonymized images)
  2. analysis/blind_pack/rubric_blank.csv       (Section 3.3 blank scoring CSV)
  3. analysis/blind_pack/blind_review.html      (offline interactive scoring UI)

Usage:
    python -m analysis.prepare_blind
    python -m analysis.prepare_blind --runs-dir runs --out-dir analysis/blind_pack --seed 42
    python -m analysis.prepare_blind --include-all-rounds

Conforms strictly to A1_项目统一框架与开发规范.pdf Sections 3.3 and 4.4.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from analysis.rubric import RUBRIC_CSV_COLUMNS, RUBRIC_SPEC, parse_exp_id

try:
    from PIL import Image, ImageDraw  # type: ignore

    HAS_PIL = True
except ImportError:
    HAS_PIL = False


ROUND_DIR_RE = re.compile(r"^round_(\d+)$")

TASK_LABELS: Dict[str, str] = {
    "main_pelican": "Pelican riding a bicycle (鹈鹕骑自行车)",
    "heldout_penguin_scooter": "Penguin riding a kick scooter (企鹅滑滑板车)",
    "heldout_bear_tricycle": "Bear riding a tricycle (熊骑三轮车)",
}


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


def _resolve_screenshot_path(
    round_dir: Path,
    repo_root: Path,
    rel_or_abs: Optional[str],
) -> Optional[Path]:
    if not rel_or_abs:
        return None
    candidate = Path(rel_or_abs)
    if candidate.is_absolute() and candidate.exists():
        return candidate
    for base in (round_dir, round_dir.parent, repo_root):
        p = base / candidate
        if p.exists() and p.is_file():
            return p
    return None


def _stitch_contact_sheet_if_possible(
    round_dir: Path,
    eval_data: Optional[Dict[str, Any]],
    repo_root: Path,
    dest_path: Path,
) -> bool:
    """If Pillow is available and individual shots exist, build a 2x3 contact sheet."""
    if not HAS_PIL:
        return False
    shot_keys = ["phase_0", "phase_90", "phase_180", "phase_270", "view_side", "view_front"]
    shots_dict = (eval_data or {}).get("screenshots") or {}
    images: List[Tuple[str, Path]] = []
    for key in shot_keys:
        p = _resolve_screenshot_path(round_dir, repo_root, shots_dict.get(key))
        if p is None:
            fallback = round_dir / "shots" / f"{key}.png"
            if fallback.exists():
                p = fallback
        if p is not None:
            images.append((key, p))
    if not images:
        return False

    tile_w, tile_h = 640, 360
    cols, rows = 3, 2
    canvas = Image.new("RGB", (tile_w * cols, tile_h * rows), (24, 28, 36))
    draw = ImageDraw.Draw(canvas)
    for idx, (label, img_path) in enumerate(images[:6]):
        r, c = divmod(idx, cols)
        try:
            with Image.open(img_path) as im:
                im_rgb = im.convert("RGB").resize((tile_w, tile_h))
                canvas.paste(im_rgb, (c * tile_w, r * tile_h))
                draw.rectangle([c * tile_w + 8, r * tile_h + 8, c * tile_w + 150, r * tile_h + 34], fill=(15, 23, 42))
                draw.text((c * tile_w + 16, r * tile_h + 14), label, fill=(248, 250, 252))
        except OSError:
            continue
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest_path)
    return True


def _locate_best_image(
    round_dir: Path,
    eval_data: Optional[Dict[str, Any]],
    repo_root: Path,
    dest_path: Path,
) -> Tuple[Optional[Path], bool]:
    """Copy or synthesize the image for a round into dest_path. Returns (source_path, has_image)."""
    shots_dict = (eval_data or {}).get("screenshots") or {}

    # 1. Preferred: contact_sheet from eval.json or shots/contact_sheet.png
    cs_path = _resolve_screenshot_path(round_dir, repo_root, shots_dict.get("contact_sheet"))
    if cs_path is None:
        direct_cs = round_dir / "shots" / "contact_sheet.png"
        if direct_cs.exists():
            cs_path = direct_cs
    if cs_path is not None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cs_path, dest_path)
        return cs_path, True

    # 2. Try stitching individual shots if Pillow is installed
    if _stitch_contact_sheet_if_possible(round_dir, eval_data, repo_root, dest_path):
        return round_dir / "shots", True

    # 3. Fallback: pick first available shot (preferring phase_0.png)
    for key in ("phase_0", "view_side", "view_front", "phase_90", "phase_180", "phase_270"):
        p = _resolve_screenshot_path(round_dir, repo_root, shots_dict.get(key))
        if p is None:
            cand = round_dir / "shots" / f"{key}.png"
            if cand.exists():
                p = cand
        if p is not None:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest_path)
            return p, True

    shots_dir = round_dir / "shots"
    if shots_dir.exists():
        pngs = sorted(shots_dir.glob("*.png"))
        if pngs:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pngs[0], dest_path)
            return pngs[0], True

    return None, False


def _render_blind_review_html(public_items: List[Dict[str, Any]]) -> str:
    """Build a self-contained offline HTML app for 3-rater blind rubric scoring."""
    items_json = json.dumps(public_items, ensure_ascii=False)
    rubric_json = json.dumps(RUBRIC_SPEC, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>A1 盲评打分工具 — Blind Rubric Scorer</title>
  <style>
    :root {{
      --bg: #f4f6fa;
      --card: #ffffff;
      --primary: #1d4ed8;
      --primary-soft: #eff6ff;
      --text: #111827;
      --muted: #6b7280;
      --border: #e5e7eb;
      --ok: #15803d;
      --warn: #b45309;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    header {{
      background: #0f172a;
      color: #f8fafc;
      padding: 14px 24px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      position: sticky;
      top: 0;
      z-index: 10;
    }}
    header h1 {{ margin: 0; font-size: 16px; font-weight: 600; }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }}
    .toolbar input, .toolbar button, .toolbar label.btn {{
      font-size: 13px;
      padding: 6px 12px;
      border-radius: 6px;
      border: 1px solid #334155;
    }}
    .toolbar input {{
      background: #1e293b;
      color: #fff;
      width: 140px;
    }}
    .btn {{
      background: #2563eb;
      color: #fff;
      border: none;
      cursor: pointer;
      font-weight: 500;
    }}
    .btn.secondary {{ background: #334155; }}
    .btn.success {{ background: #15803d; }}
    .btn:disabled {{ opacity: 0.45; cursor: not-allowed; }}
    .progress-bar-wrap {{
      height: 4px;
      background: #cbd5e1;
      width: 100%;
    }}
    .progress-bar {{
      height: 100%;
      background: #22c55e;
      width: 0%;
      transition: width 0.2s ease;
    }}
    main {{
      max-width: 1440px;
      margin: 18px auto;
      padding: 0 20px 32px;
      display: grid;
      grid-template-columns: minmax(0, 1.45fr) minmax(340px, 1fr);
      gap: 18px;
    }}
    @media (max-width: 980px) {{
      main {{ grid-template-columns: 1fr; }}
    }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }}
    .meta-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
      gap: 8px;
      flex-wrap: wrap;
    }}
    .badge {{
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      background: var(--primary-soft);
      color: var(--primary);
    }}
    .badge.task {{ background: #fef3c7; color: #92400e; }}
    .img-box {{
      width: 100%;
      min-height: 420px;
      background: #0f172a;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}
    .img-box img {{
      max-width: 100%;
      max-height: 74vh;
      object-fit: contain;
      display: block;
    }}
    .no-img {{
      color: #f8fafc;
      text-align: center;
      padding: 36px;
      line-height: 1.7;
    }}
    .rubric-item {{
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      margin-bottom: 10px;
    }}
    .rubric-title {{
      font-size: 13.5px;
      font-weight: 600;
      margin-bottom: 8px;
      display: flex;
      justify-content: space-between;
    }}
    .score-btns {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
    }}
    .score-btn {{
      text-align: left;
      padding: 8px;
      border-radius: 6px;
      border: 1.5px solid var(--border);
      background: #fff;
      cursor: pointer;
      font-size: 12px;
      line-height: 1.4;
      color: var(--text);
      transition: all 0.12s ease;
    }}
    .score-btn:hover {{ border-color: #93c5fd; background: #f8fafc; }}
    .score-btn.active {{
      border-color: var(--primary);
      background: var(--primary-soft);
      box-shadow: 0 0 0 1px var(--primary);
    }}
    .score-btn strong {{
      display: block;
      font-size: 13px;
      margin-bottom: 2px;
      color: var(--primary);
    }}
    textarea {{
      width: 100%;
      min-height: 64px;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px 10px;
      font-family: inherit;
      font-size: 13px;
      resize: vertical;
    }}
    .nav-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-top: 14px;
      gap: 10px;
    }}
    .nav-row button {{
      padding: 8px 16px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #fff;
      cursor: pointer;
      font-size: 13px;
      font-weight: 600;
    }}
    .nav-row button.primary {{
      background: var(--primary);
      color: #fff;
      border-color: var(--primary);
    }}
    .pill-strip {{
      margin-top: 12px;
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }}
    .pill {{
      font-size: 11px;
      padding: 3px 7px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: #fff;
      cursor: pointer;
    }}
    .pill.done {{ background: #dcfce7; border-color: #86efac; color: #166534; }}
    .pill.current {{ border-color: var(--primary); font-weight: 700; box-shadow: 0 0 0 1px var(--primary); }}
  </style>
</head>
<body>
  <header>
    <h1>A1 盲评打分工具（Blind Rubric 0–2 分制）</h1>
    <div class="toolbar">
      <span style="font-size:12px;color:#cbd5e1;">评分人 ID:</span>
      <input id="raterInput" type="text" placeholder="如 member_a" value="member_a" />
      <span id="statusText" style="font-size:12px;color:#93c5fd;">0 / 0 已完成</span>
      <label class="btn secondary" style="display:inline-flex;align-items:center;">
        导入 CSV 续评
        <input id="importCsv" type="file" accept=".csv" style="display:none;" />
      </label>
      <button id="exportBtn" class="btn success" type="button">导出 rubric_scores.csv</button>
    </div>
  </header>
  <div class="progress-bar-wrap"><div id="progressBar" class="progress-bar"></div></div>

  <main>
    <section class="panel">
      <div class="meta-row">
        <div>
          <span id="blindIdBadge" class="badge">BLIND_001</span>
          <span id="taskBadge" class="badge task">Task</span>
        </div>
        <span id="indexText" style="font-size:13px;color:var(--muted);">1 / 1</span>
      </div>
      <div id="imgBox" class="img-box"></div>
      <div class="pill-strip" id="pillStrip"></div>
    </section>

    <section class="panel">
      <div id="rubricContainer"></div>
      <div style="margin-top:8px;">
        <div style="font-size:13px;font-weight:600;margin-bottom:5px;">备注 Notes（可选，如穿模/脱脚/缺失部件说明）</div>
        <textarea id="notesInput" placeholder="简短记录观察到的优点或缺陷..."></textarea>
      </div>
      <div class="nav-row">
        <button id="prevBtn" type="button">← 上一个 (A / ←)</button>
        <button id="zeroAllBtn" type="button" title="黑屏或报错时一键全 0">一键全 0 分</button>
        <button id="nextBtn" class="primary" type="button">下一个 (D / →) →</button>
      </div>
    </section>
  </main>

  <script>
    const ITEMS = {items_json};
    const RUBRIC = {rubric_json};
    const FIELDS = RUBRIC.map(r => r.key);
    const STORAGE_KEY = "a1_blind_rubric_scores_v1";

    let currentIdx = 0;
    let state = {{ rater_id: "member_a", scores: {{}} }};

    try {{
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (saved && typeof saved === "object") {{
        state.rater_id = saved.rater_id || "member_a";
        state.scores = saved.scores || {{}};
      }}
    }} catch (e) {{}}

    const raterInput = document.getElementById("raterInput");
    const statusText = document.getElementById("statusText");
    const progressBar = document.getElementById("progressBar");
    const blindIdBadge = document.getElementById("blindIdBadge");
    const taskBadge = document.getElementById("taskBadge");
    const indexText = document.getElementById("indexText");
    const imgBox = document.getElementById("imgBox");
    const rubricContainer = document.getElementById("rubricContainer");
    const notesInput = document.getElementById("notesInput");
    const pillStrip = document.getElementById("pillStrip");

    raterInput.value = state.rater_id;
    raterInput.addEventListener("input", () => {{
      state.rater_id = raterInput.value.trim() || "member_a";
      persist();
    }});

    function persist() {{
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      updateProgress();
    }}

    function isComplete(blindId) {{
      const s = state.scores[blindId];
      if (!s) return false;
      return FIELDS.every(f => s[f] === 0 || s[f] === 1 || s[f] === 2);
    }}

    function updateProgress() {{
      const done = ITEMS.filter(it => isComplete(it.blind_id)).length;
      statusText.textContent = `${{done}} / ${{ITEMS.length}} 已完成`;
      const pct = ITEMS.length ? (done / ITEMS.length * 100) : 0;
      progressBar.style.width = `${{pct.toFixed(1)}}%`;
      renderPills();
    }}

    function renderPills() {{
      pillStrip.innerHTML = "";
      ITEMS.forEach((it, idx) => {{
        const b = document.createElement("button");
        b.type = "button";
        b.className = "pill" + (isComplete(it.blind_id) ? " done" : "") + (idx === currentIdx ? " current" : "");
        b.textContent = it.blind_id.replace("BLIND_", "#");
        b.addEventListener("click", () => {{ currentIdx = idx; render(); }});
        pillStrip.appendChild(b);
      }});
    }}

    function render() {{
      if (!ITEMS.length) {{
        imgBox.innerHTML = '<div class="no-img">当前没有待评分样本。请先运行实验后再执行 prepare_blind.py。</div>';
        return;
      }}
      const item = ITEMS[currentIdx];
      const rec = state.scores[item.blind_id] || {{}};
      blindIdBadge.textContent = item.blind_id;
      taskBadge.textContent = "目标任务: " + item.task_label;
      indexText.textContent = `${{currentIdx + 1}} / ${{ITEMS.length}}`;

      if (item.has_image && item.image_rel) {{
        imgBox.innerHTML = `<img src="${{item.image_rel}}" alt="${{item.blind_id}}" />`;
      }} else {{
        imgBox.innerHTML = `<div class="no-img"><strong>${{item.blind_id}}</strong><br/>该样本未能生成有效渲染截图（可能启动或渲染失败）。<br/>请按量表规则评分（通常各项为 0 分）。</div>`;
      }}

      rubricContainer.innerHTML = "";
      RUBRIC.forEach(spec => {{
        const wrap = document.createElement("div");
        wrap.className = "rubric-item";
        const curVal = rec[spec.key];
        wrap.innerHTML = `<div class="rubric-title"><span>${{spec.title_zh}} (${{spec.key}})</span><span style="color:var(--primary)">${{curVal !== undefined ? curVal + " 分" : "未评"}}</span></div>`;
        const btnRow = document.createElement("div");
        btnRow.className = "score-btns";
        [0, 1, 2].forEach(val => {{
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "score-btn" + (curVal === val ? " active" : "");
          btn.innerHTML = `<strong>${{val}} 分</strong>${{spec.levels[String(val)]}}`;
          btn.addEventListener("click", () => {{
            state.scores[item.blind_id] = Object.assign({{}}, state.scores[item.blind_id] || {{}}, {{ [spec.key]: val }});
            persist();
            render();
          }});
          btnRow.appendChild(btn);
        }});
        wrap.appendChild(btnRow);
        rubricContainer.appendChild(wrap);
      }});

      notesInput.value = rec.notes || "";
      document.getElementById("prevBtn").disabled = currentIdx === 0;
      document.getElementById("nextBtn").disabled = currentIdx === ITEMS.length - 1;
      updateProgress();
    }}

    notesInput.addEventListener("input", () => {{
      if (!ITEMS.length) return;
      const bid = ITEMS[currentIdx].blind_id;
      state.scores[bid] = Object.assign({{}}, state.scores[bid] || {{}}, {{ notes: notesInput.value }});
      persist();
    }});

    document.getElementById("prevBtn").addEventListener("click", () => {{
      if (currentIdx > 0) {{ currentIdx--; render(); }}
    }});
    document.getElementById("nextBtn").addEventListener("click", () => {{
      if (currentIdx < ITEMS.length - 1) {{ currentIdx++; render(); }}
    }});
    document.getElementById("zeroAllBtn").addEventListener("click", () => {{
      if (!ITEMS.length) return;
      const bid = ITEMS[currentIdx].blind_id;
      const patch = {{ notes: (state.scores[bid] && state.scores[bid].notes) || "render/launch failed" }};
      FIELDS.forEach(f => patch[f] = 0);
      state.scores[bid] = Object.assign({{}}, state.scores[bid] || {{}}, patch);
      persist();
      render();
    }});

    document.addEventListener("keydown", (e) => {{
      if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
      if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") {{
        if (currentIdx > 0) {{ currentIdx--; render(); }}
      }} else if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") {{
        if (currentIdx < ITEMS.length - 1) {{ currentIdx++; render(); }}
      }}
    }});

    function csvEscape(v) {{
      const s = String(v ?? "");
      if (/[",\\n\\r]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
      return s;
    }}

    document.getElementById("exportBtn").addEventListener("click", () => {{
      const rater = (state.rater_id || "member_a").trim();
      const header = ["blind_id", "rater_id", ...FIELDS, "notes"].join(",");
      const lines = [header];
      ITEMS.forEach(it => {{
        const rec = state.scores[it.blind_id] || {{}};
        const row = [
          it.blind_id,
          rater,
          ...FIELDS.map(f => rec[f] !== undefined ? rec[f] : ""),
          (rec.notes || "").replace(/\\r?\\n/g, " ")
        ].map(csvEscape).join(",");
        lines.push(row);
      }});
      const blob = new Blob([lines.join("\\n") + "\\n"], {{ type: "text/csv;charset=utf-8;" }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `rubric_scores_${{rater}}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    }});

    function parseCsvLine(line) {{
      const out = [];
      let cur = "";
      let inQuotes = false;
      for (let i = 0; i < line.length; i++) {{
        const ch = line[i];
        if (inQuotes) {{
          if (ch === '"' && line[i + 1] === '"') {{ cur += '"'; i++; }}
          else if (ch === '"') {{ inQuotes = false; }}
          else {{ cur += ch; }}
        }} else {{
          if (ch === '"') {{ inQuotes = true; }}
          else if (ch === ',') {{ out.push(cur); cur = ""; }}
          else {{ cur += ch; }}
        }}
      }}
      out.push(cur);
      return out;
    }}

    document.getElementById("importCsv").addEventListener("change", (e) => {{
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {{
        const text = String(reader.result || "").replace(/^\\uFEFF/, "");
        const rows = text.split(/\\r?\\n/).filter(Boolean);
        if (rows.length < 2) return;
        const headers = parseCsvLine(rows[0]).map(h => h.trim());
        for (let i = 1; i < rows.length; i++) {{
          const clean = parseCsvLine(rows[i]);
          const obj = {{}};
          headers.forEach((h, idx) => obj[h] = (clean[idx] || "").trim());
          if (!obj.blind_id) continue;
          if (obj.rater_id) {{
            state.rater_id = obj.rater_id;
            raterInput.value = obj.rater_id;
          }}
          const rec = {{ notes: obj.notes || "" }};
          FIELDS.forEach(f => {{
            if (obj[f] === "0" || obj[f] === "1" || obj[f] === "2") rec[f] = Number(obj[f]);
          }});
          state.scores[obj.blind_id] = rec;
        }}
        persist();
        render();
      }};
      reader.readAsText(file, "utf-8");
    }});

    render();
  </script>
</body>
</html>
"""


def prepare_blind_pack(
    runs_dir: Path,
    out_dir: Path,
    mapping_out: Path,
    seed: int = 42,
    include_all_rounds: bool = False,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build anonymized blind pack and write secret mapping JSON."""
    repo_root = repo_root or Path.cwd()
    raw_entries: List[Dict[str, Any]] = []

    if runs_dir.exists():
        for exp_dir in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
            rounds = _discover_rounds(exp_dir)
            if not rounds:
                continue

            trace_data = _read_json(exp_dir / "trace.json")
            inferred = parse_exp_id(exp_dir.name)
            model = (trace_data or {}).get("model") or inferred["model"]
            condition = (trace_data or {}).get("condition") or inferred["condition"]
            task_id = (trace_data or {}).get("task_id") or inferred["task_id"]
            exp_seed = (trace_data or {}).get("seed")
            if exp_seed is None:
                exp_seed = inferred["seed"]

            if include_all_rounds:
                selected_rounds = rounds
            else:
                final_round_idx = ((trace_data or {}).get("summary") or {}).get("final_round")
                round_map = dict(rounds)
                if isinstance(final_round_idx, int) and final_round_idx in round_map:
                    selected_rounds = [(final_round_idx, round_map[final_round_idx])]
                else:
                    selected_rounds = [rounds[-1]]

            for r_idx, r_dir in selected_rounds:
                eval_data = _read_json(r_dir / "eval.json")
                launch_ok = bool(((eval_data or {}).get("runtime") or {}).get("launch_success", False))
                raw_entries.append(
                    {
                        "exp_id": exp_dir.name,
                        "round_idx": r_idx,
                        "round_dir": r_dir,
                        "eval_data": eval_data,
                        "model": model,
                        "condition": condition,
                        "task_id": task_id,
                        "seed": exp_seed,
                        "launch_success": launch_ok,
                    }
                )

    rng = random.Random(seed)
    rng.shuffle(raw_entries)

    images_dir = out_dir / "images"
    if images_dir.exists():
        shutil.rmtree(images_dir)
    images_dir.mkdir(parents=True, exist_ok=True)

    mapping_records: List[Dict[str, Any]] = []
    public_items: List[Dict[str, Any]] = []

    for idx, entry in enumerate(raw_entries, start=1):
        blind_id = f"BLIND_{idx:03d}"
        dest_img = images_dir / f"{blind_id}.png"
        src_img, has_image = _locate_best_image(
            round_dir=entry["round_dir"],
            eval_data=entry["eval_data"],
            repo_root=repo_root,
            dest_path=dest_img,
        )
        task_id = str(entry["task_id"])
        task_label = TASK_LABELS.get(task_id, task_id)

        mapping_records.append(
            {
                "blind_id": blind_id,
                "exp_id": entry["exp_id"],
                "round_idx": entry["round_idx"],
                "model": entry["model"],
                "condition": entry["condition"],
                "task_id": task_id,
                "seed": entry["seed"],
                "launch_success": entry["launch_success"],
                "has_image": has_image,
                "source_image": str(src_img) if src_img else None,
                "blind_image": f"images/{blind_id}.png" if has_image else None,
            }
        )
        # Strictly zero leakage of model, condition, seed, or round in public items
        public_items.append(
            {
                "blind_id": blind_id,
                "task_id": task_id,
                "task_label": task_label,
                "has_image": has_image,
                "image_rel": f"images/{blind_id}.png" if has_image else None,
            }
        )

    # 1. Write secret mapping (gitignored)
    mapping_payload = {
        "schema_version": "1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "include_all_rounds": include_all_rounds,
        "total_items": len(mapping_records),
        "items": mapping_records,
    }
    mapping_out.parent.mkdir(parents=True, exist_ok=True)
    with mapping_out.open("w", encoding="utf-8") as f:
        json.dump(mapping_payload, f, ensure_ascii=False, indent=2)

    # 2. Write blank CSV for manual/spreadsheet scoring
    blank_csv = out_dir / "rubric_blank.csv"
    with blank_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(RUBRIC_CSV_COLUMNS))
        writer.writeheader()
        for item in public_items:
            writer.writerow(
                {
                    "blind_id": item["blind_id"],
                    "rater_id": "",
                    "recognizability": "",
                    "vehicle_structure": "",
                    "coordination": "",
                    "visual_quality": "",
                    "notes": "",
                }
            )

    # 3. Write offline HTML blind review tool
    review_html = out_dir / "blind_review.html"
    review_html.write_text(_render_blind_review_html(public_items), encoding="utf-8")

    # 4. Write public manifest (no leaky metadata)
    manifest_path = out_dir / "blind_manifest.json"
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "schema_version": "1.0",
                "total_items": len(public_items),
                "items": public_items,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    return {
        "total_items": len(mapping_records),
        "images_copied": sum(1 for r in mapping_records if r["has_image"]),
        "out_dir": str(out_dir),
        "mapping_out": str(mapping_out),
        "review_html": str(review_html),
        "blank_csv": str(blank_csv),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect experiment screenshots and build an anonymized blind-scoring pack."
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="Directory containing experiment runs.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("analysis/blind_pack"),
        help="Output directory for anonymized images, blank CSV, and interactive HTML scorer.",
    )
    parser.add_argument(
        "--mapping-out",
        type=Path,
        default=Path("analysis/blind_mapping.json"),
        help="Output path for secret blind-to-experiment mapping JSON (gitignored).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for deterministic shuffling.")
    parser.add_argument(
        "--include-all-rounds",
        action="store_true",
        help="Include every round_k instead of only the final round of each experiment.",
    )
    args = parser.parse_args()

    result = prepare_blind_pack(
        runs_dir=args.runs_dir,
        out_dir=args.out_dir,
        mapping_out=args.mapping_out,
        seed=args.seed,
        include_all_rounds=args.include_all_rounds,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
