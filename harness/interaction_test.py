#!/usr/bin/env python3
"""
模块 C — harness/interaction_test.py
严格遵守《A1_项目统一框架与开发规范.pdf》第 3.1 与 4.3 节：
  - 步骤 1：干净隔离 Context 推进到 F_0=30 后再空跑 45 帧到 F_target=75，重复两次测噪声基线
            noise_baseline_diff，设定统一阈值 threshold = max(1.5, 3 * noise_baseline_diff)
  - 步骤 2：4 项标准交互（Canvas 几何中心 640,360）：
            drag_right (+220px, 15步), drag_left (-220px, 15步),
            drag_up (-140px, 15步), wheel_zoom (deltaY=-360)
  - 步骤 3：动作完成后推进到完全相同的目标帧 F_target=75 截图（等待阻尼/lerp 到位）
  - 步骤 4：双重验证判定：
            1) 通用黑盒层（必选）：同帧像素绝对差 diff > threshold
            2) 灰盒增强层（可选）：若捕获到 WebGLRenderer.render(scene, camera)，校验相机视角变化方向
"""

from __future__ import annotations

import math
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from harness.health_capture import VIEWPORT, load_virtual_clock_js


F_0 = 30
F_TARGET = 75

JS_READ_CAMERA_SPHERICAL = r"""
() => {
  const h = window.__HARNESS_THREE__;
  if (!h || !h.scene || !h.camera) return null;
  const { THREE, scene, camera } = h;
  scene.updateMatrixWorld(true);

  const box = new THREE.Box3();
  const tmpBox = new THREE.Box3();
  const tmpSphere = new THREE.Sphere();
  let hasSubj = false;
  scene.traverse((obj) => {
    if (!obj.isMesh || !obj.visible || !obj.geometry) return;
    if (!obj.geometry.boundingSphere) obj.geometry.computeBoundingSphere();
    tmpSphere.copy(obj.geometry.boundingSphere).applyMatrix4(obj.matrixWorld);
    if (tmpSphere.radius > 0.005 && tmpSphere.radius < 3.0 &&
        Math.abs(tmpSphere.center.x) < 2.5 && Math.abs(tmpSphere.center.z) < 2.5) {
      tmpBox.setFromObject(obj);
      box.union(tmpBox);
      hasSubj = true;
    }
  });
  const center = new THREE.Vector3(0, 1.0, 0);
  if (hasSubj) box.getCenter(center);

  const pos = new THREE.Vector3();
  camera.getWorldPosition(pos);
  const v = pos.clone().sub(center);
  const r = v.length();
  const az = Math.atan2(v.x, v.z);
  const pol = Math.acos(Math.max(-1, Math.min(1, v.y / Math.max(r, 1e-9))));
  return { r, az, pol };
}
"""

INTERACTION_SPECS = [
    {"action": "drag_right", "type": "drag",  "dx": +220, "dy": 0,    "steps": 15, "axis": "az",  "sign": -1},
    {"action": "drag_left",  "type": "drag",  "dx": -220, "dy": 0,    "steps": 15, "axis": "az",  "sign": +1},
    {"action": "drag_up",    "type": "drag",  "dx": 0,    "dy": -140, "steps": 15, "axis": "pol", "sign": +1},
    {"action": "wheel_zoom", "type": "wheel", "wheel_dy": -360,       "steps": 0,  "axis": "r",   "sign": -1},
]


def _wrap_angle(delta: float) -> float:
    return (delta + math.pi) % (2.0 * math.pi) - math.pi


def _to_rgb(png_bytes: bytes) -> np.ndarray:
    return np.asarray(Image.open(BytesIO(png_bytes)).convert("RGB"), dtype=np.float32)


def _replay_to_target(
    browser: Any,
    url: str,
    clock_js: str,
    spec: Optional[Dict[str, Any]],
) -> Tuple[np.ndarray, Optional[Dict[str, float]]]:
    """在全新隔离 Context 中从 0 推进至 F_0=30，执行可选操作，再精确推进至 F_target=75。"""
    ctx = browser.new_context(viewport=VIEWPORT)
    page = ctx.new_page()
    page.add_init_script(clock_js)

    try:
        page.goto(url, wait_until="load", timeout=15000)
        page.wait_for_timeout(150)
        page.evaluate(f"window.__harnessAdvanceFrames({F_0}, 1000/60)")
        cur_f = F_0

        if spec is not None:
            cx, cy = VIEWPORT["width"] * 0.5, VIEWPORT["height"] * 0.5
            if spec["type"] == "drag":
                steps = spec["steps"]
                page.mouse.move(cx, cy)
                page.mouse.down(button="left")
                for s in range(1, steps + 1):
                    page.mouse.move(cx + spec["dx"] * (s / steps), cy + spec["dy"] * (s / steps))
                    page.evaluate("window.__harnessAdvanceFrames(1, 1000/60)")
                    cur_f += 1
                page.mouse.up(button="left")
            elif spec["type"] == "wheel":
                page.mouse.move(cx, cy)
                page.mouse.wheel(0, spec["wheel_dy"])

        remaining = max(1, F_TARGET - cur_f)
        page.evaluate(f"window.__harnessAdvanceFrames({remaining}, 1000/60)")

        img_arr = _to_rgb(page.screenshot())
        cam_state = page.evaluate(JS_READ_CAMERA_SPHERICAL)
        return img_arr, cam_state
    finally:
        ctx.close()


def _check_camera_delta(
    base_cam: Optional[Dict[str, float]],
    act_cam: Optional[Dict[str, float]],
    axis: str,
    expected_sign: int,
) -> Optional[bool]:
    """灰盒增强校验：若捕获到相机球坐标，检查是否沿预期方向发生明显变化。"""
    if not base_cam or not act_cam:
        return None
    if axis == "az":
        delta = _wrap_angle(act_cam["az"] - base_cam["az"])
        return bool(delta * expected_sign > math.radians(3.0))
    if axis == "pol":
        delta = act_cam["pol"] - base_cam["pol"]
        return bool(delta * expected_sign > math.radians(2.0))
    delta = act_cam["r"] - base_cam["r"]
    return bool(delta * expected_sign > 0.03 * max(base_cam["r"], 1.0))


def run_interaction_tests(browser: Any, url: str) -> Dict[str, Any]:
    """执行模块 C：无操作噪声标定 + 4 项同帧双回放交互测试，输出严格符合 3.1 节 Schema。"""
    clock_js = load_virtual_clock_js()

    # 步骤 1：两次无操作重复回放，计算环境噪声基线
    base_a, cam_base = _replay_to_target(browser, url, clock_js, spec=None)
    base_b, _ = _replay_to_target(browser, url, clock_js, spec=None)
    noise_diff = float(np.mean(np.abs(base_a - base_b)))
    threshold = max(1.5, 3.0 * noise_diff)

    # 步骤 2-4：逐项执行 4 个标准交互并双重验证
    details: List[Dict[str, Any]] = []
    trials_passed = 0

    for spec in INTERACTION_SPECS:
        act_img, cam_act = _replay_to_target(browser, url, clock_js, spec=spec)
        diff = float(np.mean(np.abs(act_img - base_a)))
        blackbox_ok = diff > threshold
        cam_ok = _check_camera_delta(cam_base, cam_act, spec["axis"], spec["sign"])

        # 若灰盒可用则联合校验（黑盒像素变化 + 灰盒方向正确）；若灰盒不可用则按通用黑盒层判定
        passed = bool(blackbox_ok and (cam_ok if cam_ok is not None else True))
        if passed:
            trials_passed += 1

        details.append({
            "action": spec["action"],
            "diff": round(diff, 2),
            "camera_delta_ok": cam_ok,
            "passed": passed,
        })

    total = len(INTERACTION_SPECS)
    return {
        "noise_baseline_diff": round(noise_diff, 3),
        "threshold_used": round(threshold, 2),
        "trials_total": total,
        "trials_passed": trials_passed,
        "success_rate": round(trials_passed / total, 4),
        "details": details,
    }
