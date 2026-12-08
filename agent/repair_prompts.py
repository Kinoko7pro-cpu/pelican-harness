"""Module A: Prompt builders for repair_err_only and repair_visual conditions.

See A1_项目统一框架与开发规范.pdf Section 4.1.
"""

from typing import Any, Dict


def build_repair_prompt(
    original_prompt: str,
    previous_html: str,
    eval_result: Dict[str, Any],
    include_visual_guidance: bool,
) -> str:
    """Construct structured repair prompt from previous HTML and eval.json feedback."""
    raise NotImplementedError("Module A: implement build_repair_prompt")
