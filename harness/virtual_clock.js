// 模块 B + C 共享虚拟时钟：harness/virtual_clock.js
// 严格遵守《A1_项目统一框架与开发规范.pdf》第 4.2 / 4.3 节：
// 接管 requestAnimationFrame / performance.now / Date.now / Math.random，
// 暴露 window.__harnessAdvanceFrames(n, dtMs = 16.67) 实现确定性同帧回放。
(() => {
  if (window.__HARNESS_CLOCK_INSTALLED__) return;
  window.__HARNESS_CLOCK_INSTALLED__ = true;

  // 1) 固定随机种子，确保两次回放一致
  let seed = 42;
  Math.random = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };

  // 2) 接管时间与动画帧队列
  let virtualTimeMs = 0;
  let nextRafId = 1;
  const rafQueue = new Map();

  performance.now = () => virtualTimeMs;
  Date.now = () => 1700000000000 + Math.floor(virtualTimeMs);

  window.requestAnimationFrame = (cb) => {
    const id = nextRafId++;
    rafQueue.set(id, cb);
    return id;
  };
  window.cancelAnimationFrame = (id) => {
    rafQueue.delete(id);
  };

  window.__HARNESS_RAF_ERRORS__ = [];
  window.__HARNESS_FRAME_COUNT__ = 0;

  window.__harnessAdvanceFrames = (n = 1, dtMs = 1000 / 60) => {
    const steps = Math.max(0, Math.floor(n));
    for (let i = 0; i < steps; i++) {
      virtualTimeMs += dtMs;
      window.__HARNESS_FRAME_COUNT__ += 1;
      const batch = Array.from(rafQueue.entries());
      rafQueue.clear();
      for (const [, cb] of batch) {
        try {
          cb(virtualTimeMs);
        } catch (err) {
          window.__HARNESS_RAF_ERRORS__.push(String(err));
        }
      }
    }
    return {
      frame: window.__HARNESS_FRAME_COUNT__,
      timeMs: virtualTimeMs,
    };
  };

  window.__harnessGetTime = () => virtualTimeMs;
})();
