"""Run from the pelican-harness root with python -m agent.run_experiment."""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

from .llm_client import call_model, model_prices
from .repair_prompts import build_repair_messages


TASKS = ("main_pelican", "heldout_penguin_scooter", "heldout_bear_tricycle")
CONDITIONS = ("oneshot", "independent_b3", "repair_err_only", "repair_visual")
FENCE = re.compile(
    r"^[ \t]*(?P<fence>(?P<mark>[`~])(?P=mark){2,})[ \t]*(?:html)?[ \t]*\r?\n"
    r"(?P<body>.*?)^[ \t]*(?P=fence)(?P=mark)*[ \t]*\r?$",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
NUMBER = (int, float)
EVALUATION_SCHEMA = {
    "schema_version": str,
    "html_path": str,
    "evaluated_at": str,
    "static_checks": {
        "has_svg": bool,
        "has_canvas_2d_in_user_code": bool,
        "has_external_3d_model": bool,
        "external_urls": [str],
        "passed": bool,
    },
    "runtime": {
        "launch_success": bool,
        "console_errors": [str],
        "page_errors": [str],
        "network_errors": [str],
        "canvas_found": bool,
        "canvas_size": [int],
        "non_blank_canvas": bool,
        "pixel_std": NUMBER,
        "is_animating": bool,
        "frame_diff_mean": NUMBER,
        "wall_clock_sec": NUMBER,
    },
    "interaction": {
        "noise_baseline_diff": NUMBER,
        "threshold_used": NUMBER,
        "trials_total": int,
        "trials_passed": int,
        "success_rate": NUMBER,
        "details": [{
            "action": str,
            "diff": NUMBER,
            "camera_delta_ok": bool,
            "passed": bool,
        }],
    },
    "screenshots": {
        "phase_0": str,
        "phase_90": str,
        "phase_180": str,
        "phase_270": str,
        "view_side": str,
        "view_front": str,
        "contact_sheet": str,
    },
    "feedback_summary": str,
}


class _DocumentBounds(HTMLParser):
    """Find actual document tags, ignoring tag-like strings in scripts and comments."""

    CDATA_CONTENT_ELEMENTS = (*HTMLParser.CDATA_CONTENT_ELEMENTS, "title", "textarea")

    def __init__(self, source: str):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_offsets = [0] + [m.end() for m in re.finditer("\n", source)]
        self.start = None
        self.end = None
        self.optional_end = None
        self.has_html_tag = False
        self.multiple_documents = False

    def source_offset(self) -> int:
        line, column = self.getpos()
        return self.line_offsets[line - 1] + column

    def handle_decl(self, decl):
        if decl.lower().split()[:2] == ["doctype", "html"]:
            if self.start is None:
                self.start = self.source_offset()
            else:
                self.multiple_documents = True

    def handle_starttag(self, tag, attrs):
        if tag == "html":
            if self.has_html_tag or self.end is not None:
                self.multiple_documents = True
            self.has_html_tag = True
        elif tag in {"head", "body"} and self.end is not None:
            self.multiple_documents = True
        if self.start is None and tag in {"html", "head", "body"}:
            self.start = self.source_offset()

    def handle_endtag(self, tag):
        if self.start is None or self.end is not None:
            return
        if tag in {"html", "body", "script"}:
            end = self.source.index(">", self.source_offset()) + 1
            if tag == "html":
                self.end = end
            else:
                self.optional_end = end


def extract_html(raw_text: str) -> str | None:
    if re.match(r"[\s\ufeff]*(?:<!doctype\s+html\b|<html\b)", raw_text, re.IGNORECASE):
        candidates = [raw_text]
    else:
        candidates = [match["body"] for match in FENCE.finditer(raw_text)] or [raw_text]
    document = None
    for source in candidates:
        bounds = _DocumentBounds(source)
        try:
            bounds.feed(source)
            bounds.close()
        except (ValueError, AssertionError):
            continue
        if bounds.multiple_documents:
            return None
        end = bounds.end
        # HTML5 also permits omitting the closing body and html tags.
        if end is None and bounds.optional_end and not source[bounds.optional_end:].strip():
            end = bounds.optional_end
        if bounds.start is not None and end is not None:
            if document is not None:
                return None
            document = source[bounds.start:end]
    return document


def _validate_evaluation_value(value, schema, field: str) -> None:
    if isinstance(schema, dict):
        if type(value) is not dict:
            raise ValueError(f"{field}: expected an object")
        missing = schema.keys() - value.keys()
        unexpected = value.keys() - schema.keys()
        if missing or unexpected:
            raise ValueError(
                f"{field}: missing fields {sorted(missing)}, unexpected fields {sorted(unexpected)}"
            )
        for name, expected in schema.items():
            _validate_evaluation_value(value[name], expected, f"{field}.{name}")
    elif isinstance(schema, list):
        if type(value) is not list:
            raise ValueError(f"{field}: expected an array")
        for index, item in enumerate(value):
            _validate_evaluation_value(item, schema[0], f"{field}[{index}]")
    elif schema == NUMBER:
        if type(value) not in NUMBER or (type(value) is float and not math.isfinite(value)):
            raise ValueError(f"{field}: expected a finite number")
    elif type(value) is not schema:
        raise ValueError(f"{field}: expected {schema.__name__}")


def read_evaluation(path: Path) -> dict:
    data = json.loads(path.read_bytes())
    _validate_evaluation_value(data, EVALUATION_SCHEMA, str(path))
    if data["schema_version"] != "1.0":
        raise ValueError(f"{path}.schema_version: expected 1.0")
    if len(data["runtime"]["canvas_size"]) != 2:
        raise ValueError(f"{path}.runtime.canvas_size: expected width and height")
    if not 0 <= data["interaction"]["success_rate"] <= 1:
        raise ValueError(f"Invalid interaction.success_rate in {path}")
    return data


def evaluate_round(round_dir: Path) -> dict:
    output = round_dir / "eval.json"
    command = [
        sys.executable, "-m", "harness.evaluate", str(round_dir / "index.html"),
        "--out", str(output),
    ]
    mirror = os.environ.get("PELICAN_EVAL_CDN_MIRROR")
    if mirror:
        command.extend(("--cdn_mirror", mirror))
    subprocess.run(command, check=True)
    return read_evaluation(output)


def write_trace(path: Path, trace: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(trace, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def finish_evaluation(directory: Path, row: dict) -> dict:
    eval_path = directory / "eval.json"
    if "launch_success" in row:
        return read_evaluation(eval_path)

    raw = (directory / "raw_response.txt").read_bytes().decode("utf-8")
    html = extract_html(raw)
    html_path = directory / "index.html"
    # Even a malformed response has a real, blank input that B+C can
    # evaluate and screenshot. Its original text is preserved separately.
    html_path.write_bytes((html or "").encode("utf-8"))
    evaluation = evaluate_round(directory)
    launched = evaluation["runtime"]["launch_success"]
    if html is None and launched:
        raise ValueError("Evaluator reported launch success for an empty HTML file")
    row.update({
        "html_path": html_path.relative_to(directory.parent).as_posix(),
        "eval_path": eval_path.relative_to(directory.parent).as_posix(),
        "launch_success": launched,
        "interaction_success_rate": float(evaluation["interaction"]["success_rate"]),
    })
    return evaluation


def summarize(rounds: list[dict], condition: str, elapsed: float) -> dict:
    final = rounds[-1]
    if condition == "independent_b3":
        # Keep every sample. Equal scores select the earliest representative.
        final = max(rounds, key=lambda row: (row["launch_success"], row["interaction_success_rate"]))
    return {
        "total_calls": len(rounds),
        "total_tokens": sum(row["total_tokens"] for row in rounds),
        "total_cost_usd": math.fsum(row["estimated_cost_usd"] for row in rounds),
        "total_wall_clock_sec": elapsed,
        "final_round": final["round_idx"],
        "final_launch_success": final["launch_success"],
        "final_interaction_rate": final["interaction_success_rate"],
    }


def run_experiment(model: str, condition: str, task: str, seed: int, budget: int) -> Path:
    if condition not in CONDITIONS or task not in TASKS or not model.strip():
        raise ValueError("Invalid model, condition or task")
    if budget < 1 or (condition == "independent_b3" and budget < 3):
        raise ValueError("A positive budget is required; independent_b3 requires 3 calls")
    limit = 1 if condition == "oneshot" else min(3, budget)
    prompt_path = Path("prompts") / f"{task}.txt"
    prompt = prompt_path.read_bytes().decode("utf-8")  # Preserve frozen line endings.
    if not prompt.strip():
        raise ValueError(f"Empty frozen prompt: {prompt_path}")
    if not Path("harness/evaluate.py").is_file():
        raise FileNotFoundError("Missing team evaluator: harness/evaluate.py")
    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("Missing OPENAI_API_KEY for the configured endpoint")
    prices = model_prices(model)

    task_label = task.removeprefix("main_").removeprefix("heldout_")
    exp_id = f"{quote(model, safe='')}__{condition}__{task_label}__s{seed}"
    exp_dir = Path("runs") / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    trace_path = exp_dir / "trace.json"
    pending_path = exp_dir / "trace.partial.json"
    lock = exp_dir / ".running"
    # Exclusive creation prevents two CLI processes spending the same run's budget.
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError(f"Run is locked: {lock}. Check for an active process before recovery.")
    try:
        metadata = {
            "schema_version": "1.0", "exp_id": exp_id, "model": model,
            "condition": condition, "task_id": task, "seed": seed, "budget_calls": limit,
        }
        existing = trace_path if trace_path.is_file() else pending_path
        if existing.is_file():
            trace = json.loads(existing.read_bytes())
            if any(trace.get(key) != value for key, value in metadata.items()):
                raise ValueError(f"Existing experiment has a different configuration: {existing}")
            if existing == trace_path:
                return trace_path
        else:
            if any(child != lock for child in exp_dir.iterdir()):
                raise ValueError(f"Unrecognized existing experiment files in {exp_dir}")
            trace = {**metadata, "rounds": []}
        elapsed_before = trace.pop("elapsed_sec", 0.0)
        started = time.perf_counter()

        def checkpoint():
            elapsed = elapsed_before + (time.perf_counter() - started)
            write_trace(pending_path, {**trace, "elapsed_sec": elapsed})

        rounds = trace["rounds"]
        rng = random.Random(seed)
        messages = [{"role": "user", "content": prompt}]
        for idx in range(1, limit + 1):
            # Matched conditions share the first seed. Subsequent independent
            # samples receive distinct reproducible requests with fresh context.
            call_seed = seed if idx == 1 else rng.randrange(0, 2**31)
            directory = exp_dir / f"round_{idx}"
            raw_path = directory / "raw_response.txt"
            html_path = directory / "index.html"
            if idx > len(rounds):
                directory.mkdir()
                row = {"round_idx": idx}
                rounds.append(row)
                checkpoint()  # Reserve the call before sending, including on timeout.
                reply = call_model(model, messages, call_seed)
                raw_path.write_bytes(reply.raw_text.encode("utf-8"))
                row.update(reply.metrics(prices))
                checkpoint()
            else:
                row = rounds[idx - 1]
                if "total_tokens" not in row:
                    raise ValueError(f"Call {idx} has unconfirmed usage; automatic replay is disabled")
            try:
                evaluation = finish_evaluation(directory, row)
            finally:
                # Include time already spent in a failed evaluator before resuming.
                checkpoint()
            if idx < limit and condition.startswith("repair_"):
                previous = html_path.read_bytes() or raw_path.read_bytes()
                messages = build_repair_messages(
                    condition, previous.decode("utf-8"), evaluation, directory
                )

        elapsed = elapsed_before + (time.perf_counter() - started)
        trace["summary"] = summarize(rounds, condition, elapsed)
        write_trace(trace_path, trace)
        pending_path.unlink()
        return trace_path
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Requires prompts/<task>.txt, harness/evaluate.py and OPENAI_API_KEY. "
        "Use OPENAI_BASE_URL for a compatible API and PELICAN_PRICES_JSON for custom rates. "
        "Set PELICAN_EVAL_CDN_MIRROR to pass a CDN mirror to a compatible evaluator."
    ))
    parser.add_argument("--model", required=True)
    parser.add_argument("--condition", required=True, choices=CONDITIONS)
    parser.add_argument("--task", required=True, choices=TASKS)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--budget", type=int, default=3)
    args = parser.parse_args()
    try:
        print(run_experiment(**vars(args)))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Experiment stopped: {error}\n")


if __name__ == "__main__":
    main()
