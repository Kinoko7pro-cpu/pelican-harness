"""Module D (Optional): Automated VLM-as-a-Judge scoring on anonymized blind_pack images.

Reads analysis/blind_pack/blind_manifest.json (strictly blinded: only blind_id,
task_label, and anonymized PNG path), evaluates each contact sheet against the exact
0-2 Rubric in A1_项目统一框架与开发规范.pdf Section 4.4, outputs analysis/vlm_scores.csv
in the Section 3.3 CSV format, and optionally computes Spearman/Pearson correlations
against human blind scores.

Uses Python 3.9+ stdlib only (no external SDKs required).

Usage:
    # Offline self-test
    python -m analysis.vlm_judge --provider mock

    # OpenAI / OpenAI-compatible (e.g. GPT-4o, OpenRouter, Qwen-VL)
    OPENAI_API_KEY=... python -m analysis.vlm_judge --provider openai --model gpt-4o

    # Google Gemini
    GEMINI_API_KEY=... python -m analysis.vlm_judge --provider gemini --model gemini-2.5-pro

    # Anthropic Claude
    ANTHROPIC_API_KEY=... python -m analysis.vlm_judge --provider anthropic --model claude-sonnet-4-20250514
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from analysis.rubric import (
    RUBRIC_FIELDS,
    RUBRIC_SPEC,
    RubricRow,
    compute_vlm_human_correlation,
    load_rubric_csv,
    write_rubric_csv,
)


def build_vlm_prompt(task_label: str) -> str:
    rubric_lines = []
    for spec in RUBRIC_SPEC:
        rubric_lines.append(
            f"- {spec['key']} ({spec['title_en']}):\n"
            f"    0: {spec['levels_en'][0]}\n"
            f"    1: {spec['levels_en'][1]}\n"
            f"    2: {spec['levels_en'][2]}"
        )
    rubric_text = "\n".join(rubric_lines)
    return (
        "You are a strict, impartial 3D graphics evaluator grading a contact sheet of a "
        "procedural Three.js scene.\n"
        f"Target prompt subject: {task_label}\n\n"
        "The image shows multiple animation phases (e.g. phase_0/90/180/270) and camera angles "
        "(e.g. view_side, view_front).\n"
        "Score each of the 4 criteria below using ONLY an integer in {0, 1, 2}:\n"
        f"{rubric_text}\n\n"
        "Return ONLY valid JSON with these exact keys and no extra text:\n"
        '{"recognizability": 0|1|2, "vehicle_structure": 0|1|2, '
        '"coordination": 0|1|2, "visual_quality": 0|1|2, "notes": "brief justification"}'
    )


def _encode_png_b64(img_path: Path) -> str:
    return base64.b64encode(img_path.read_bytes()).decode("ascii")


def _http_post_json(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: int = 90) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
        return json.loads(body)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {err_body[:400]}") from exc


def _call_openai(
    model: str,
    prompt: str,
    img_b64: str,
    api_key: str,
    base_url: str,
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    payload = {
        "model": model,
        "temperature": 0.0,
        "max_tokens": 300,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img_b64}"},
                    },
                ],
            }
        ],
    }
    resp = _http_post_json(url, headers, payload)
    return str(resp["choices"][0]["message"]["content"])


def _call_gemini(
    model: str,
    prompt: str,
    img_b64: str,
    api_key: str,
    base_url: str,
) -> str:
    # Auto-route Vertex AI Express keys (prefix "AQ.") to aiplatform.googleapis.com
    if api_key.startswith("AQ.") and "generativelanguage.googleapis.com" in base_url:
        url = (
            f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
            f"?key={api_key}"
        )
    elif "aiplatform.googleapis.com" in base_url:
        url = (
            f"{base_url.rstrip('/')}/v1/publishers/google/models/{model}:generateContent"
            f"?key={api_key}"
        )
    else:
        url = (
            f"{base_url.rstrip('/')}/v1beta/models/{model}:generateContent"
            f"?key={api_key}"
        )
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/png", "data": img_b64}},
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    resp = _http_post_json(url, headers, payload)
    return str(resp["candidates"][0]["content"]["parts"][0]["text"])


def _call_anthropic(
    model: str,
    prompt: str,
    img_b64: str,
    api_key: str,
    base_url: str,
) -> str:
    url = base_url.rstrip("/") + "/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    payload = {
        "model": model,
        "max_tokens": 300,
        "temperature": 0.0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": img_b64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    }
    resp = _http_post_json(url, headers, payload)
    parts = resp.get("content") or []
    texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text"]
    return "\n".join(texts)


def _call_mock(img_path: Path, blind_id: str) -> str:
    """Deterministic offline scorer based on image byte hash (for self-testing)."""
    digest = hashlib.sha256(img_path.read_bytes()).digest()
    scores = {
        field: digest[idx] % 3 for idx, field in enumerate(RUBRIC_FIELDS)
    }
    scores["notes"] = f"mock vlm score for {blind_id}"
    return json.dumps(scores)


def parse_vlm_json(raw_text: str) -> Tuple[Dict[str, int], str]:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", text, re.S)
        if brace:
            text = brace.group(0)

    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("VLM response is not a JSON object")

    parsed: Dict[str, int] = {}
    for field in RUBRIC_FIELDS:
        if field not in obj:
            raise ValueError(f"Missing required field {field!r} in VLM JSON")
        val = int(obj[field])
        if val not in (0, 1, 2):
            raise ValueError(f"Field {field!r} out of range {{0,1,2}}: {val}")
        parsed[field] = val
    notes = str(obj.get("notes") or "").replace("\n", " ").strip()
    return parsed, notes


def run_vlm_judge(
    blind_dir: Path,
    out_csv: Path,
    provider: str,
    model: str,
    rater_id: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    resume: bool = True,
    sleep_sec: float = 0.0,
    human_csv: Optional[Path] = None,
    corr_out: Optional[Path] = None,
) -> Dict[str, Any]:
    manifest_path = blind_dir / "blind_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Blind manifest not found at {manifest_path}. Run `python -m analysis.prepare_blind` first."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = manifest.get("items") or []
    judge_rater = rater_id or f"vlm_{provider}_{model}".replace("/", "_")

    existing_rows: Dict[str, RubricRow] = {}
    if resume and out_csv.exists():
        for row in load_rubric_csv([out_csv]):
            if row.rater_id == judge_rater:
                existing_rows[row.blind_id] = row

    resolved_key = api_key
    if provider != "mock" and not resolved_key:
        env_map = {
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
        }
        env_name = env_map[provider]
        resolved_key = os.environ.get(env_name)
        if not resolved_key:
            raise EnvironmentError(f"Missing API key: set {env_name} or pass --api-key.")

    default_urls = {
        "openai": "https://api.openai.com/v1",
        "gemini": "https://generativelanguage.googleapis.com",
        "anthropic": "https://api.anthropic.com",
    }
    resolved_url = base_url or default_urls.get(provider, "")

    final_rows: List[RubricRow] = []
    scored_now = 0
    skipped_resume = 0

    for item in items:
        blind_id = str(item["blind_id"])
        if blind_id in existing_rows:
            final_rows.append(existing_rows[blind_id])
            skipped_resume += 1
            continue

        if not item.get("has_image") or not item.get("image_rel"):
            final_rows.append(
                RubricRow(
                    blind_id=blind_id,
                    rater_id=judge_rater,
                    recognizability=0,
                    vehicle_structure=0,
                    coordination=0,
                    visual_quality=0,
                    notes="no screenshot / render failed",
                )
            )
            scored_now += 1
            continue

        img_path = blind_dir / str(item["image_rel"])
        prompt = build_vlm_prompt(str(item.get("task_label") or item.get("task_id") or "3D scene"))

        if provider == "mock":
            raw_text = _call_mock(img_path, blind_id)
        else:
            img_b64 = _encode_png_b64(img_path)
            if provider == "openai":
                raw_text = _call_openai(model, prompt, img_b64, resolved_key or "", resolved_url)
            elif provider == "gemini":
                raw_text = _call_gemini(model, prompt, img_b64, resolved_key or "", resolved_url)
            elif provider == "anthropic":
                raw_text = _call_anthropic(model, prompt, img_b64, resolved_key or "", resolved_url)
            else:
                raise ValueError(f"Unsupported provider: {provider}")

        scores, notes = parse_vlm_json(raw_text)
        final_rows.append(
            RubricRow(
                blind_id=blind_id,
                rater_id=judge_rater,
                recognizability=scores["recognizability"],
                vehicle_structure=scores["vehicle_structure"],
                coordination=scores["coordination"],
                visual_quality=scores["visual_quality"],
                notes=notes,
            )
        )
        scored_now += 1
        # Incrementally persist after every item so crashes don't lose API spend
        write_rubric_csv(out_csv, final_rows)
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    write_rubric_csv(out_csv, final_rows)

    summary: Dict[str, Any] = {
        "rater_id": judge_rater,
        "total_items": len(items),
        "scored_now": scored_now,
        "skipped_resume": skipped_resume,
        "out_csv": str(out_csv),
    }

    if human_csv and human_csv.exists():
        human_rows = load_rubric_csv([human_csv])
        if human_rows:
            corr = compute_vlm_human_correlation(human_rows, final_rows)
            summary["human_correlation"] = corr
            if corr_out:
                corr_out.parent.mkdir(parents=True, exist_ok=True)
                corr_out.write_text(json.dumps(corr, ensure_ascii=False, indent=2), encoding="utf-8")
                summary["corr_out"] = str(corr_out)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Automated VLM-as-a-Judge scoring on anonymized blind_pack images."
    )
    parser.add_argument("--blind-dir", type=Path, default=Path("analysis/blind_pack"))
    parser.add_argument("--out", type=Path, default=Path("analysis/vlm_scores.csv"))
    parser.add_argument(
        "--provider",
        choices=["openai", "gemini", "anthropic", "mock"],
        default="openai",
    )
    parser.add_argument("--model", default="gpt-4o", help="VLM model name.")
    parser.add_argument("--rater-id", default=None, help="Override rater_id written to CSV.")
    parser.add_argument("--base-url", default=None, help="Optional custom API base URL.")
    parser.add_argument("--api-key", default=None, help="Optional API key (defaults to env var).")
    parser.add_argument("--no-resume", action="store_true", help="Re-score all items from scratch.")
    parser.add_argument("--sleep", type=float, default=0.0, help="Seconds to sleep between API calls.")
    parser.add_argument("--human-csv", type=Path, default=Path("analysis/rubric_scores.csv"))
    parser.add_argument("--corr-out", type=Path, default=Path("analysis/reports/vlm_correlation.json"))
    args = parser.parse_args()

    res = run_vlm_judge(
        blind_dir=args.blind_dir,
        out_csv=args.out,
        provider=args.provider,
        model=args.model,
        rater_id=args.rater_id,
        base_url=args.base_url,
        api_key=args.api_key,
        resume=not args.no_resume,
        sleep_sec=args.sleep,
        human_csv=args.human_csv,
        corr_out=args.corr_out,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
