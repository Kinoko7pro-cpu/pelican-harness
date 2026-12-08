"""Module C: Deterministic twin-replay interaction success rate tester.

Measures drag_right, drag_left, drag_up, and wheel_zoom against a no-op baseline
captured at the exact same virtual frame.
See A1_项目统一框架与开发规范.pdf Sections 3.1 & 4.3.
"""

from pathlib import Path
from typing import Any, Dict


def run_interaction_tests(html_path: Path) -> Dict[str, Any]:
    """Run twin-replay interaction trials and return the 'interaction' block for eval.json."""
    raise NotImplementedError("Module C: implement run_interaction_tests")
