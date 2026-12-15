/* ==========================================================================
   分段切换（.seg）· GSAP 增强层
   --------------------------------------------------------------------------
   分工：
   - 状态（选中哪一档）永远由 input[type=radio] 决定，CSS 兜底可用（断网 / noanim / 减弱动效）
   - 检测到 GSAP 时才给 .seg 加 .seg--anim：接管滑块的 xPercent 与面板的 autoAlpha
   - 没有 GSAP：不加类，继续用 app.css 里的 transform / opacity 过渡
   规则依据 gsap-core / gsap-timeline 技能：
   - 用 transform 别名 xPercent，不碰 left/width
   - 交叉淡入用 autoAlpha（0 时自动 visibility:hidden，不会挡住点击）
   - 多步用 timeline + position 参数，不靠 delay 串
   ========================================================================== */
(function () {
  const params = new URLSearchParams(location.search);
  const NOANIM = params.get('noanim') === '1';
  /* motion=1 强制播动画；motion=0 强制关（调试/对比用） */
  const MOTION = params.get('motion');
  const REDUCE = MOTION === '1' ? false
    : MOTION === '0' ? true
      : (window.matchMedia &&
         window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  if (!window.gsap || NOANIM || REDUCE) {
    document.documentElement.classList.add('seg-css');   // 纯 CSS 模式
    return;
  }

  document.documentElement.classList.add('seg-gsap');

  const SEGS = Array.from(document.querySelectorAll('.seg'));
  SEGS.forEach(initSeg);

  function initSeg(seg) {
    const inputs = Array.from(seg.querySelectorAll(':scope > input[type="radio"]'));
    const thumb = seg.querySelector('.seg-bar .seg-thumb');
    const panes = Array.from(seg.querySelectorAll('.seg-panes > .seg-pane'));
    if (inputs.length < 2 || !thumb || !panes.length) return;

    // 通知 CSS：本组由 GSAP 驱动，关掉过渡
    seg.classList.add('seg--anim');

    const indexOfChecked = () => Math.max(0, inputs.findIndex(i => i.checked));
    let current = indexOfChecked();
    let tl = null;

    /* 初始态：直接对齐到当前选中档，不做入场动画 */
    gsap.set(thumb, { xPercent: current * 100, x: 0 });
    panes.forEach((p, i) => { gsap.set(p, { autoAlpha: i === current ? 1 : 0, y: 0 }); p.classList.toggle('is-on', i === current); });

    /* 一档 = 一条 timeline；位置参数让「滑块 / 旧档 / 新档」叠在同一段时间里 */
    inputs.forEach(input => {
      input.addEventListener('change', () => {
        const next = indexOfChecked();
        if (next === current) return;

        const dir = next > current ? 1 : -1;   // 先判方向，再更新 current
        const out = panes[current];
        const into = panes[next];
        current = next;
        if (out) out.classList.remove('is-on');
        if (into) into.classList.add('is-on');

        if (tl) tl.kill();                 // 快速连点时只留最新一条
        tl = gsap.timeline({ defaults: { overwrite: 'auto' } });

        /* 滑块：从当前所在格一路滑到目标格。
           用 power2.inOut —— 起步慢、中段加速、末段收住，第一帧就不会"弹射"出去 */
        tl.to(thumb, {
          xPercent: next * 100,
          duration: .46,
          ease: 'power2.inOut',
        }, 0);

        /* 旧页：顺着移动方向滑出去并淡出 */
        if (out) {
          tl.to(out, {
            autoAlpha: 0, x: -26 * dir, duration: .24, ease: 'power1.in',
          }, 0);
        }
        /* 新页：从反方向滑进来（这就是"选中类型对应的页面切换"） */
        if (into) {
          tl.fromTo(into,
            { autoAlpha: 0, x: 30 * dir, y: 0 },
            { autoAlpha: 1, x: 0, y: 0, duration: .46, ease: 'power2.out' },
            .05);
        }
      });
    });

    /* 窗口尺寸变了，一格宽度也变了：直接归位，不重播动画 */
    window.addEventListener('resize', () => {
      gsap.set(thumb, { xPercent: current * 100 });
    });
  }
})();

