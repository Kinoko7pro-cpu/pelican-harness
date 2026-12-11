#!/usr/bin/env python3
"""
模块 B — harness/health_capture.py
严格遵守《A1_项目统一框架与开发规范.pdf》第 3.1 与 4.2 节：
  - 静态合规检查（过滤 >10000 字符压缩单行库与注释，检查 SVG / 2D Canvas / 外部 3D 模型，提取 external_urls）
  - Playwright 干净隔离视口 1280x720 + 注入 virtual_clock.js
  - 报错捕获（console_errors / page_errors / network_errors）
  - 非黑屏（灰度标准差 pixel_std > 5.0）与动画存活（推进 60 帧像素差 frame_diff_mean > 0.5）
  - 多相位截图（frame = 15, 35, 55, 75 -> phase_0/90/180/270.png）+ 侧视/正视 -> 合成 2x3 contact_sheet.png
"""

from __future__ import annotations

import http.server
import re
import socketserver
import threading
import time
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw


VIEWPORT = {"width": 1280, "height": 720}

# 灰盒增强 Hook：拦截 ES Module 的 new THREE.WebGLRenderer(...) 实例 render，供模块 C 校验相机位姿
THREE_PROXY_WRAPPER_JS = r"""import * as __RAW_THREE__ from 'three';
const THREE = Object.assign({}, __RAW_THREE__, {
  WebGLRenderer: new Proxy(__RAW_THREE__.WebGLRenderer, {
    construct(target, args, newTarget) {
      const inst = Reflect.construct(target, args, newTarget);
      const origRender = inst.render.bind(inst);
      inst.render = function(scene, camera) {
        window.__HARNESS_THREE__ = { THREE: __RAW_THREE__, renderer: inst, scene, camera };
        return origRender(scene, camera);
      };
      return inst;
    }
  })
});"""


def inject_three_hook(html_text: str) -> str:
    """非侵入式在内存中注入 Three.js Proxy Hook，捕获 scene/camera（若非标准 import 则原样返回）。"""
    pat = re.compile(r"import\s+\*\s+as\s+THREE\s+from\s+['\"]three['\"]\s*;?")
    replaced, count = pat.subn(THREE_PROXY_WRAPPER_JS, html_text, count=1)
    if count > 0:
        return replaced
    pat_cdn = re.compile(
        r"import\s+\*\s+as\s+THREE\s+from\s+(['\"][^'\"]*three(?:\.module)?(?:\.min)?\.js['\"])\s*;?"
    )
    m = pat_cdn.search(html_text)
    if m:
        snippet = THREE_PROXY_WRAPPER_JS.replace("'three'", m.group(1), 1)
        return html_text[: m.start()] + snippet + html_text[m.end() :]
    return html_text


def _strip_comments(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"(?<!:)//[^\n]*", "", text)
    return text


def run_static_checks(html_text: str) -> Dict[str, Any]:
    """严格按 3.1 & 4.2 节执行静态合规检查，避开压缩单行库与注释误报。"""
    # 提取外链 URL
    external_urls = sorted(set(re.findall(r"https?://[^\s'\"<>)\]]+", html_text)))

    # 过滤单行长度 > 10000 字符的内联压缩库（如 three.min.js）
    user_lines = [ln for ln in html_text.splitlines() if len(ln) <= 10000]
    cleaned = _strip_comments("\n".join(user_lines))

    has_svg = bool(re.search(r"<svg\b|createElementNS\([^)]*svg", cleaned, flags=re.IGNORECASE))
    has_canvas_2d = bool(re.search(r"getContext\s*\(\s*['\"]2d['\"]\s*\)", cleaned, flags=re.IGNORECASE))
    has_external_3d = bool(
        re.search(
            r"\b(GLTFLoader|OBJLoader|FBXLoader|STLLoader|ColladaLoader)\b|['\"][^'\"]+\.(glb|gltf|obj|fbx)['\"]",
            cleaned,
            flags=re.IGNORECASE,
        )
    )

    passed = not (has_svg or has_canvas_2d or has_external_3d)
    return {
        "has_svg": has_svg,
        "has_canvas_2d_in_user_code": has_canvas_2d,
        "has_external_3d_model": has_external_3d,
        "external_urls": external_urls,
        "passed": passed,
    }


def start_html_server(html_path: Path) -> Tuple[socketserver.TCPServer, str, str]:
    """启动本地临时 HTTP 服务承载注入 Hook 后的 HTML，避免 file:// CORS 限制。"""
    raw_html = html_path.read_text(encoding="utf-8", errors="replace")
    hooked_bytes = inject_three_hook(raw_html).encode("utf-8")

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(hooked_bytes)))
            self.end_headers()
            self.wfile.write(hooked_bytes)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}/index.html", raw_html


def load_virtual_clock_js() -> str:
    clock_path = Path(__file__).parent / "virtual_clock.js"
    return clock_path.read_text(encoding="utf-8")


def _png_bytes_to_gray_array(png_bytes: bytes) -> np.ndarray:
    img = Image.open(BytesIO(png_bytes)).convert("L")
    return np.asarray(img, dtype=np.float32)


def _png_bytes_to_rgb_array(png_bytes: bytes) -> np.ndarray:
    img = Image.open(BytesIO(png_bytes)).convert("RGB")
    return np.asarray(img, dtype=np.float32)


def _build_contact_sheet_2x3(shot_items: List[Tuple[str, Path]], out_path: Path) -> None:
    """将 6 张截图（4 相位 + 侧视 + 正视）合成带标签的 2x3 网格图 contact_sheet.png。"""
    thumb_w, thumb_h = 426, 240
    header_h, gap = 28, 6
    cols, rows = 3, 2
    canvas_w = cols * thumb_w + (cols - 1) * gap
    canvas_h = rows * (thumb_h + header_h) + (rows - 1) * gap

    canvas = Image.new("RGB", (canvas_w, canvas_h), (18, 22, 30))
    draw = ImageDraw.Draw(canvas)

    for idx, (label, path) in enumerate(shot_items[:6]):
        r, c = divmod(idx, cols)
        ox = c * (thumb_w + gap)
        oy = r * (thumb_h + header_h + gap)
        draw.text((ox + 10, oy + 6), label, fill=(230, 240, 255))
        if path.exists():
            im = Image.open(path).convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
            canvas.paste(im, (ox, oy + header_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def _drag_canvas(page: Any, dx: float, dy: float, steps: int = 12) -> None:
    cx, cy = VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5
    page.mouse.move(cx, cy)
    page.mouse.down(button="left")
    for s in range(1, steps + 1):
        page.mouse.move(cx + dx * (s / steps), cy + dy * (s / steps))
        page.evaluate("window.__harnessAdvanceFrames(1, 1000/60)")
    page.mouse.up(button="left")
    page.evaluate("window.__harnessAdvanceFrames(25, 1000/60)")


def run_health_and_capture(
    browser: Any,
    url: str,
    static_passed: bool,
    shots_dir: Path,
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    执行模块 B：启动检查、报错/网络错误捕获、黑屏与动画检测、4 相位 + 2 视角截图与 2x3 contact_sheet。
    """
    t0 = time.perf_counter()
    shots_dir.mkdir(parents=True, exist_ok=True)
    clock_js = load_virtual_clock_js()

    console_errors: List[str] = []
    page_errors: List[str] = []
    network_errors: List[str] = []

    context = browser.new_context(viewport=VIEWPORT)
    page = context.new_page()
    page.add_init_script(clock_js)

    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("requestfailed", lambda req: network_errors.append(f"{req.url} ({req.failure})"))

    try:
        page.goto(url, wait_until="load", timeout=15000)
    except Exception as exc:
        page_errors.append(f"goto_failed: {exc}")

    # 等待首帧模块脚本执行并推进到第 10 帧
    page.wait_for_timeout(200)
    page.evaluate("window.__harnessAdvanceFrames(10, 1000/60)")

    # 检查 canvas 是否存在及尺寸
    canvas_info = page.evaluate("""() => {
      const c = document.querySelector('canvas');
      if (!c) return { found: false, size: [0, 0] };
      const r = c.getBoundingClientRect();
      return { found: true, size: [Math.round(r.width), Math.round(r.height)] };
    }""")
    canvas_found = bool(canvas_info["found"] and canvas_info["size"][0] > 0 and canvas_info["size"][1] > 0)
    canvas_size = canvas_info["size"]

    # 帧 10 截图（用于动画存活比对）
    frame10_bytes = page.screenshot()

    # 4 相位截图：frame = 15, 35, 55, 75
    phase_targets = [
        ("phase_0", 15, "phase_0 (f=15)"),
        ("phase_90", 35, "phase_90 (f=35)"),
        ("phase_180", 55, "phase_180 (f=55)"),
        ("phase_270", 75, "phase_270 (f=75)"),
    ]
    current_frame = 10
    frame70_bytes: Optional[bytes] = None
    shot_files: Dict[str, str] = {}
    sheet_items: List[Tuple[str, Path]] = []

    for key, target_f, label in phase_targets:
        if current_frame < 70 <= target_f:
            page.evaluate(f"window.__harnessAdvanceFrames({70 - current_frame}, 1000/60)")
            current_frame = 70
            frame70_bytes = page.screenshot()
        if target_f > current_frame:
            page.evaluate(f"window.__harnessAdvanceFrames({target_f - current_frame}, 1000/60)")
            current_frame = target_f

        out_p = shots_dir / f"{key}.png"
        page.screenshot(path=str(out_p))
        shot_files[key] = f"shots/{key}.png"
        sheet_items.append((label, out_p))

    if frame70_bytes is None:
        frame70_bytes = page.screenshot()

    # 计算黑屏检测（灰度标准差 > 5.0）与动画存活检测（帧 10 vs 帧 70 平均绝对像素差 > 0.5）
    gray_std = float(np.std(_png_bytes_to_gray_array(frame70_bytes)))
    non_blank = gray_std > 5.0
    frame_diff_mean = float(
        np.mean(np.abs(_png_bytes_to_rgb_array(frame70_bytes) - _png_bytes_to_rgb_array(frame10_bytes)))
    )
    is_animating = frame_diff_mean > 0.5

    # 收集 RAF 回调内部抛出的异常
    raf_errs = page.evaluate("window.__HARNESS_RAF_ERRORS__ || []")
    for e in raf_errs:
        if e not in page_errors:
            page_errors.append(e)

    context.close()

    # 额外 2 个视角：侧视（view_side）与正视（view_front），各自在干净上下文中拖动获取
    for view_key, dx, dy, label in [
        ("view_side", -160, 0, "view_side"),
        ("view_front", 150, -30, "view_front"),
    ]:
        v_ctx = browser.new_context(viewport=VIEWPORT)
        v_page = v_ctx.new_page()
        v_page.add_init_script(clock_js)
        try:
            v_page.goto(url, wait_until="load", timeout=15000)
            v_page.wait_for_timeout(150)
            v_page.evaluate("window.__harnessAdvanceFrames(30, 1000/60)")
            _drag_canvas(v_page, dx=dx, dy=dy, steps=12)
            out_p = shots_dir / f"{view_key}.png"
            v_page.screenshot(path=str(out_p))
            shot_files[view_key] = f"shots/{view_key}.png"
            sheet_items.append((label, out_p))
        finally:
            v_ctx.close()

    # 合成 2x3 contact_sheet.png
    cs_path = shots_dir / "contact_sheet.png"
    _build_contact_sheet_2x3(sheet_items, cs_path)
    shot_files["contact_sheet"] = "shots/contact_sheet.png"

    launch_success = bool(
        static_passed
        and len(page_errors) == 0
        and len(console_errors) == 0
        and canvas_found
        and non_blank
    )

    runtime_dict = {
        "launch_success": launch_success,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "network_errors": network_errors,
        "canvas_found": canvas_found,
        "canvas_size": canvas_size,
        "non_blank_canvas": non_blank,
        "pixel_std": round(gray_std, 2),
        "is_animating": is_animating,
        "frame_diff_mean": round(frame_diff_mean, 2),
        "wall_clock_sec": round(time.perf_counter() - t0, 2),
    }
    return runtime_dict, shot_files
