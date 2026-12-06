if (window.SplitText) gsap.registerPlugin(SplitText);

/* GSAP 加载失败（断网 / CDN 不通）时的兜底：不做动画，但保证能登录进系统 */
const HAS_GSAP = !!window.gsap;
if (!HAS_GSAP) document.documentElement.classList.add('no-gsap');

/* ============ 顶部真实时间 / 地区（不是写死的装饰文字） ============ */
const WEEK = ['SUN','MON','TUE','WED','THU','FRI','SAT'];
function tick() {
  const d = new Date();
  const p = n => String(n).padStart(2, '0');
  document.getElementById('clock').textContent = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  document.getElementById('dateStr').textContent =
    `${d.getFullYear()}.${p(d.getMonth() + 1)}.${p(d.getDate())} ${WEEK[d.getDay()]}`;
}
tick(); setInterval(tick, 1000);

(function region() {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai';
  const off = -new Date().getTimezoneOffset() / 60;
  document.getElementById('region').textContent =
    tz.toUpperCase() + ' · UTC' + (off >= 0 ? '+' : '') + off;
})();

/* ============ 拆字（SplitText 优先，失败降级） ============ */
function splitChars(el) {
  if (window.SplitText) return new SplitText(el, { type: 'chars' }).chars;
  const t = el.textContent; el.textContent = '';
  return [...t].map(c => {
    const s = document.createElement('span');
    s.className = 'char'; s.textContent = c === ' ' ? ' ' : c;
    el.appendChild(s); return s;
  });
}

/* ============ 元素与状态 ============ */
const gate    = document.getElementById('gate');
const app     = document.getElementById('app');
const wipeEl  = document.getElementById('wipe');
const hint    = document.getElementById('hint');
const wipe    = { v: 90 };                      // 90 = 全透明，0 = 橙色铺满
const applyWipe = () => wipeEl.style.setProperty('--wipe', wipe.v.toFixed(3) + 'deg');

const qs = new URLSearchParams(location.search);
const AUTO = qs.get('auto') === '1';            // 自动演示：不等点击直接登录
const FREEZE = qs.has('freeze') ? parseFloat(qs.get('freeze')) : null;
// 默认就播动画；只有显式 ?noanim=1 才关闭。
// 注意：不要再根据系统 prefers-reduced-motion 自动关闭 ——
// 之前就是它让"点登录后直接跳到业务页"，看起来像没播动画。
const NOANIM = qs.get('noanim') === '1';

let tlIntro = null;      // 第一幕：黑底入场
let tlTrans = null;      // 第二幕：点登录后的橙幕转场
let loadChars = [];
const LOADING_EL = document.getElementById('loadingText');
const LOADING_RAW = LOADING_EL.textContent;

/* ---- 加载指示器：5 个小黑方块，靠"复制"自己递进排列 ---- */
const SQ_COUNT = 5, SQ_SIZE = 16, SQ_GAP = 10;
const sqRow = document.getElementById('sqRow');
const squares = [];
for (let i = 0; i < SQ_COUNT; i++) {
  const d = document.createElement('div');
  d.className = 'sq';
  d.style.left = (i * (SQ_SIZE + SQ_GAP)) + 'px';   // 最终位置（水平一排）
  sqRow.appendChild(d);
  squares.push(d);
}

function resetState() {
  /* ---- 复位 ---- */
  gate.style.display = 'flex';
  wipeEl.style.display = 'none';
  wipe.v = 90; applyWipe();
  gsap.set(app, { opacity: 0 });
  gsap.set('.gate-top', { opacity: 0, y: -16 });
  gsap.set('.gate-foot', { opacity: 0 });
  gsap.set('.reveal-block', { scaleX: 0, transformOrigin: 'left center' });
  gsap.set('.title-line .text', { opacity: 0 });
  gsap.set('.subtitle', { opacity: 0, y: 14 });
  gsap.set('.login-card', { opacity: 0, y: 30 });
  gsap.set('.card-title, .field, .login-btn, .tip', { opacity: 0, y: 16 });
  gsap.set(['.sq-row', '#loadingText'], { opacity: 1, y: 0 });
  gsap.set('.sq-row', { scale: 1 });
  // 方块初始全部隐藏（否则一转橙幕就先出现一条黑条）
  gsap.set(squares, { opacity: 0, scale: .35, rotate: 90, x: 0, y: SQ_SIZE });
  gsap.set('.app-top', { opacity: 0, y: -30 });
  gsap.set('.stat-card', { opacity: 0, y: 24 });
  gsap.set('.side li', { opacity: 0, x: -12 });
  gsap.set(hint, { opacity: 0 });
  document.getElementById('errMsg').textContent = '';
  if (btn) { btn.disabled = false; btn.textContent = '登 录'; }

  // 复位后再拆字，避免重复 SplitText 导致嵌套 span
  LOADING_EL.textContent = LOADING_RAW;
  loadChars = splitChars(LOADING_EL);
  gsap.set(loadChars, { opacity: 0, y: 6 });
}

function playIntro() {
  if (tlIntro) tlIntro.kill();
  if (tlTrans) { tlTrans.kill(); tlTrans = null; }
  resetState();

  tlIntro = gsap.timeline({ defaults: { ease: 'power2.out' } });

  /* ================= 第一幕：黑底入场（登录页） ================= */
  tlIntro.to('.gate-top', { opacity: 1, y: 0, duration: .6, ease: 'power3.out' })
    .addLabel('titles', '-=0.2');

  // 两行大标题：白/橙滑块先盖住，再把 origin 切到右侧缩回
  // 节奏说明：每行"盖住 0.45s → 停一拍 → 缩回 0.55s"，两行错开 0.22s
  document.querySelectorAll('.title-line').forEach((line, i) => {
    const off = i * 0.22;
    const text = line.querySelector('.text');
    tlIntro.to([line.querySelector('.orange'), line.querySelector('.white')], {
      scaleX: 1, duration: .45, stagger: .08, ease: 'power3.in'
    }, 'titles+=' + off);
    tlIntro.set(text, { opacity: 1, immediateRender: false }, 'titles+=' + (off + 0.53));
    tlIntro.to([line.querySelector('.white'), line.querySelector('.orange')], {
      scaleX: 0, transformOrigin: 'right center',
      duration: .55, stagger: .08, ease: 'power3.out'
    }, 'titles+=' + (off + 0.53));
  });

  // 两行都揭示完，留一拍再出副标题
  tlIntro.to('.subtitle', { opacity: 1, y: 0, duration: .6 }, '+=0.25')
    .to('.gate-foot', { opacity: 1, duration: .6 }, '<')
    /* 登录面板（原人像位）浮起，字段级联 */
    .to('.login-card', { opacity: 1, y: 0, duration: .7, ease: 'power3.out' }, '-=0.45')
    .to(['.card-title', '.field', '.login-btn', '.tip'], {
      opacity: 1, y: 0, duration: .45, stagger: .08
    }, '-=0.35')
    .to(hint, { opacity: 1, duration: .4 }, '-=0.2');

  // 自动演示模式（?auto=1）：入场播完自动提交登录
  tlIntro.eventCallback('onComplete', () => { if (AUTO) doLogin(); });

  return tlIntro;
}

/* =====================================================================
   第二幕：点「登录」之后才创建并播放的转场时间线
   独立成一条 timeline，不再用 addPause + resume —— 那样会踩"恢复后
   直接追到末尾"的坑（后台标签页 / ticker 追帧 / 减少动效），
   表现出来就是"点了登录但动画一闪而过 = 没播"。
   ===================================================================== */
function playTransition() {
  if (tlTrans) tlTrans.kill();
  tlTrans = gsap.timeline({ defaults: { ease: 'power2.out' } });

  /* 节奏总表（≈4.0s）：
     0.00–0.85 橙幕擦入 | 0.95–2.05 方块逐个递进 | 2.05 整排呼吸
     1.95–2.65 LOADING 文字 | 2.85–3.15 内容淡出 | 3.15–4.00 橙幕擦出
     3.35 起业务页入场（与擦出重叠）                                        */

  /* ① 橙幕擦入（90° → 0°） */
  tlTrans.set(wipeEl, { display: 'flex' })
    .to(hint, { opacity: 0, duration: .25 }, 0)
    .to(wipe, { v: 0, duration: .85, ease: 'power2.inOut', onUpdate: applyWipe })
    .to({}, { duration: 0.1 });

  /* ② 小黑方块：从上一个的右下角"复制"出来 → 旋转 → 归位，逐个递进
        起点 x=-10px（前一个的右边）、y=+16px（前一个的下边） */
  const t0 = 0.95;
  tlTrans.to(squares[0], {
    opacity: 1, scale: 1, rotate: 0, y: 0,
    duration: .42, ease: 'back.out(2)'
  }, t0);

  for (let i = 1; i < squares.length; i++) {
    tlTrans.fromTo(squares[i],
      { opacity: 0, scale: .35, rotate: 90, x: -SQ_GAP, y: SQ_SIZE },
      { opacity: 1, scale: 1, rotate: 0, x: 0, y: 0,
        duration: .42, ease: 'back.out(1.7)' },
      t0 + i * 0.17);
  }

  /* 方块到齐后整排呼吸一下 */
  tlTrans.to('.sq-row', {
    scale: 1.08, duration: .2, yoyo: true, repeat: 1, ease: 'sine.inOut'
  }, 2.05);

  /* ③ LOADING 字符逐个淡入（与最后一颗方块重叠）→ 短停 → 淡出 */
  tlTrans.to(loadChars, { opacity: 1, y: 0, duration: .35, stagger: .05, ease: 'power2.out' }, 1.95)
    .to({}, { duration: 0.2 }, 2.65)
    .set(gate, { display: 'none' }, 2.85)      // 橙色已满，底下换掉
    .to(['.sq-row', '#loadingText'], { opacity: 0, y: -8, duration: .3, ease: 'power2.in' }, 2.85)

  /* ④ 橙幕此刻铺满整屏 —— 直接跳业务页。
        业务页 app.html 自带同一张橙幕（0deg 起步），第一帧就是橙色，
        所以这次跳转看不到任何白闪 / 黑闪，也无缝接上了后面的"橙色退回右上角"。 */
    .call(() => {
      /* 登录成功后进真正的业务台（Flask 路由 /，数据全部来自数据库） */
      location.href = '/';
    }, null, 3.20);

  return tlTrans;
}

/* ============ 登录交互：校验通过才放行时间线 ============ */
const form = document.getElementById('loginForm');
const btn  = document.getElementById('loginBtn');

form.addEventListener('submit', async e => {
  e.preventDefault();
  const u = document.getElementById('username').value.trim();
  const p = document.getElementById('password').value;
  const err = document.getElementById('errMsg');
  const shake = dx => { if (HAS_GSAP) gsap.fromTo('.login-card', { x: dx }, { x: 0, duration: .45, ease: 'elastic.out(1,0.35)' }); };

  if (!u || !p) { err.textContent = '请输入账号和密码'; shake(-7); return; }

  err.textContent = '';
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '验证中…';

  try {
    const r = await fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ username: u, password: p })
    });
    const j = await r.json();
    if (j.code !== 0) throw new Error(j.msg || '账号或密码错误');

    document.getElementById('whoName').textContent = (j.data.user.real_name || u);
    btn.disabled = false;
    btn.textContent = old;

    if (!HAS_GSAP || NOANIM) { location.href = '/'; return; }  // 无动效：直接进业务台
    playTransition();                                          // 有动效：播完转场再跳
  } catch (ex) {
    err.textContent = ex.message || '账号或密码错误';
    btn.disabled = false;
    btn.textContent = old;
    shake(7);
  }
});

/* 自动演示 / 代码触发登录用 */
function doLogin() {
  document.getElementById('username').value = 'admin';
  document.getElementById('password').value = '123456';
  document.getElementById('loginForm').dispatchEvent(new Event('submit', { cancelable: true }));
}

document.getElementById('logoutBtn').addEventListener('click', () => {
  location.href = '/logout';
});

/* ============ 启动 / 重播 / 调试 ============ */
if (!HAS_GSAP) {
  // 静态登录页：CSS 的 .no-gsap 已把所有元素显示出来
} else if (FREEZE !== null) {
  const t = playIntro();
  t.pause();
  t.seek(FREEZE, false);       // false = 不抑制回调，否则 onUpdate 不执行
} else if (NOANIM) {
  document.documentElement.classList.add('no-anim');
} else {
  playIntro();
}

window.addEventListener('keydown', e => {
  if (HAS_GSAP && e.key.toLowerCase() === 'r') playIntro();
});