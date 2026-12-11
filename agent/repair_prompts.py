"""Feedback permitted by section 4.1 of the team specification."""

import base64
import json
from pathlib import Path


def build_repair_messages(
    condition: str, previous_html: str, evaluation: dict, round_dir: Path
) -> list[dict]:
    if condition not in {"repair_err_only", "repair_visual"}:
        raise ValueError(f"{condition!r} does not receive feedback")
    runtime = evaluation["runtime"]
    feedback = {
        "static_checks": evaluation["static_checks"],
        "runtime": {
            "console_errors": runtime["console_errors"],
            "page_errors": runtime["page_errors"],
            "is_animating": runtime["is_animating"],
        },
        "interaction": {
            "details": [
                trial for trial in evaluation["interaction"]["details"] if not trial["passed"]
            ]
        },
    }
    instruction = (
        "Repair the previous submission using the evaluator evidence. Preserve the "
        "original scene and task constraints. Return one complete runnable HTML file."
    )
    if condition == "repair_visual":
        instruction += (
            " Inspect the attached phase and viewpoint images for recognizability, "
            "coordination between the feet, pedals or ground push-off, and wheels, "
            "as well as occlusion and intersecting geometry."
        )
    text = (
        f"{instruction}\n\nPrevious submission:\n{previous_html}\n\n"
        f"Evaluator evidence:\n{json.dumps(feedback, ensure_ascii=False)}"
    )
    if condition == "repair_err_only":
        return [{"role": "user", "content": text}]

    # The path is relative to eval.json, never to the process working directory.
    relative_sheet = Path(evaluation["screenshots"]["contact_sheet"])
    round_root = round_dir.resolve()
    sheet = (round_root / relative_sheet).resolve()
    if relative_sheet.is_absolute() or not sheet.is_relative_to(round_root):
        raise ValueError("screenshots.contact_sheet must be relative to its round directory")
    png = sheet.read_bytes()
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"Expected a PNG contact sheet at {sheet}")
    image = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    content = [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": image}},
    ]
    return [{"role": "user", "content": content}]
