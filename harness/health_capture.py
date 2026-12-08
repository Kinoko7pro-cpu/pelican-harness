"""Module B: Static compliance checks, Playwright isolated launch, error capture,
blank/animation checks, and multi-phase / multi-view screenshot capture.

See A1_项目统一框架与开发规范.pdf Sections 3.1 & 4.2.
"""

from pathlib import Path
from typing import Any, Dict


def run_static_checks(html_path: Path) -> Dict[str, Any]:
    """Check HTML for forbidden <svg>, external 3D models, and 2D canvas drawing in user code."""
    raise NotImplementedError("Module B: implement run_static_checks")


def run_health_and_capture(html_path: Path, shots_dir: Path) -> Dict[str, Any]:
    """Launch HTML in an isolated Playwright context, collect runtime health & screenshots."""
    raise NotImplementedError("Module B: implement run_health_and_capture")
