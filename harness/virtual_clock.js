// Module B: Deterministic virtual clock injected via page.add_init_script().
// Must override requestAnimationFrame, performance.now, and Date.now, and expose:
//   window.__harnessAdvanceFrames(n, dtMs = 16.67)
// See A1_项目统一框架与开发规范.pdf Section 4.2 for full specification.
