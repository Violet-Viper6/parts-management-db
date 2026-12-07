/* ==========================================================================
   零件管理系统 · 业务台脚本
   ========================================================================== */
const HAS_GSAP = !!window.gsap;
if (HAS_GSAP && window.SplitText) gsap.registerPlugin(SplitText);
if (!HAS_GSAP) document.documentElement.classList.add('no-gsap');

const qs = new URLSearchParams(location.search);
const NOANIM = qs.get('noanim') === '1';
const FREEZE = qs.has('freeze') ? parseFloat(qs.get('freeze')) : null;

/* ---------------- 模块定义（导航 + 权限 + 面板 共用一份） ----------------
   kind 省略 = 业务模块（受角色权限控制，计入"可用模块"）
   kind:'ai' = 选做入口（只读样例，所有角色可见，不算业务模块）
   kind:'action' = 直接执行动作（退出登录），没有面板 */
const NAV = [
  { key:'dashboard',   zh:'总览',   en:'DASHBOARD',    ico:'grid',  c:['#ff2d78','#ff8ad0','#7b5bff'] },
  { key:'master',      zh:'基础数据', en:'MASTER DATA', ico:'db',    c:['#ff7a2d','#ffd08a','#ff2d5e'] },
  { key:'purchase',    zh:'采购',   en:'PURCHASE',     ico:'cart',  c:['#2d8bff','#8ad4ff','#4b3dff'] },
  { key:'requisition', zh:'领用',   en:'REQUISITION',  ico:'clip',  c:['#22d47a','#b9ff6a','#12a8c8'] },
  { key:'stock',       zh:'库存',   en:'STOCK',        ico:'box',   c:['#8b4dff','#d48aff','#ff5ea8'] },
  { key:'report',      zh:'报表',   en:'REPORT',       ico:'chart', c:['#ffb020','#ff6a00','#ffe08a'] },
  { key:'ai',          zh:'AI 助手', en:'AI ASSISTANT', ico:'spark', c:['#22d3ee','#a5f3fc','#3b82f6'], kind:'ai' },
  { key:'logout',      zh:'退出登录', en:'SIGN OUT',    ico:'exit',  c:['#ff5c5c','#ffb0b0','#ff2d2d'], kind:'action' },
];
const MODULES = NAV.filter(n => !n.kind);   // 真正的 6 个业务模块

const ICONS = {
  grid:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  db:'<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/><path d="M4 11.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  cart:'<circle cx="9.5" cy="20" r="1.3"/><circle cx="18" cy="20" r="1.3"/><path d="M2.5 3.5h2.6l2.5 11.7a1.8 1.8 0 0 0 1.8 1.4h8.4a1.8 1.8 0 0 0 1.8-1.4L21.5 7.5H6"/>',
  clip:'<rect x="5" y="4.5" width="14" height="16.5" rx="2.4"/><path d="M9.5 4.5V3.2h5v1.3"/><path d="M9 13.4l2.2 2.2 4.3-4.4"/>',
  box:'<path d="M3.2 8.6 12 3.4l8.8 5.2v10.3a1.6 1.6 0 0 1-1.6 1.6H4.8a1.6 1.6 0 0 1-1.6-1.6z"/><path d="M3.2 8.6 12 13.9l8.8-5.3"/><path d="M12 13.9v6.6"/>',
  chart:'<path d="M4 20.2h16"/><rect x="5.8" y="12" width="3.3" height="6.2" rx="1"/><rect x="11" y="7.8" width="3.3" height="10.4" rx="1"/><rect x="16.2" y="4.2" width="3.3" height="14" rx="1"/>',
  spark:'<path d="M11 2.8l1.9 4.9 4.9 1.9-4.9 1.9L11 16.4 9.1 11.5 4.2 9.6l4.9-1.9z"/><path d="M17.8 14.6l.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z"/>',
  exit:'<path d="M13.6 4.4H6.6A1.6 1.6 0 0 0 5 6v12a1.6 1.6 0 0 0 1.6 1.6h7"/><path d="M17.2 8.2 21 12l-3.8 3.8"/><path d="M21 12H9.6"/>',
  lock:'<rect x="4.5" y="10.5" width="15" height="10" rx="2.2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
};

/* ---------------- 角色与权限（全部来自服务端会话，前端不再写死） ---------------- */
const SESSION = window.__SESSION__ || {
  user: { id: 0, username: '', real_name: '未登录', role_code: 'requester', role_name: '' },
  perms: [], scope: '—', role_zh: '未登录', role_en: 'GUEST'
};
const ROLE = {
  zh: SESSION.role_zh,
  en: SESSION.role_en,
  scope: SESSION.scope,
  greet: SESSION.user.real_name || SESSION.user.username || '用户',
  allow: SESSION.perms || []
};
const roleKey = SESSION.user.role_code;
/* AI 是选做入口、退出是动作：两者不受业务模块权限限制 */
const can = k => (k === 'ai' || k === 'logout') ? true : ROLE.allow.indexOf(k) !== -1;
const canWrite = p => (SESSION.wperms || []).indexOf(p) !== -1;

/* ==========================================================================
   动效参数（定稿：液态弹性）。应用内不提供切换，改这里就是改全局。
   ========================================================================== */
const FX = {
  panelIn:  { from:{ scale:.9, opacity:0 },
              to:{ scale:1, opacity:1, duration:.92, ease:'elastic.out(1,.78)' } },
  panelOut: { to:{ scale:.94, opacity:0, duration:.3, ease:'back.in(1.8)' } },
  kid:      { from:{ y:16, opacity:0 },
              to:{ y:0, opacity:1, duration:.5, stagger:.035, delay:.18, ease:'back.out(1.6)' } },
  fill:     { duration:.9, delay:.28, ease:'power3.out', stagger:.06 },
  bubble:   { duration:.86, ease:'elastic.out(1,.62)', stagger:.055, fromScale:.18 },
  disc:     { duration:.8,  ease:'elastic.out(1,.7)' },
};

/* ---------------- 几何参数 ---------------- */
const DISC_CLOSED = 104;
const DISC_OPEN_SCALE = 144 / 104;
const BLOT = 56;
/* 8 个入口要「一颗一颗分开」，不能连成一条：
   相邻球心距 = 2R·sin(step/2)。这里取 R=330 / step=15°，间距 ≈86px，
   比球径 56px 多出 ~30px 空隙，goo 只会在球与圆盘之间轻微粘连，不会把 8 颗糊成一条。 */
const FAN_R = 330;
const FAN_A0 = 190, FAN_STEP = 15;

let MX = 0, MY = 0;                      // MENU 圆心
let navOpen = false;
let hoverKey = null;                     // 当前悬停的业务球（防止提示语和模块名打架）
let activePanel = null;
let navTl = null;                        // 收起动画的时间线（重开时要打断它）
const items = {};                        // key -> {blob, ico, dx, dy, ring}

/* ==========================================================================
   1. 构建导航 DOM
   ========================================================================== */
const gooWrap = document.getElementById('gooWrap');
const icoWrap = document.getElementById('icoWrap');
const discBlob = document.getElementById('discBlob');
const discRing = document.getElementById('discRing');
const discTxt  = document.getElementById('discTxt');
const discWord = document.getElementById('discWord');
const discLabel = document.getElementById('discLabel');
const discHint = document.getElementById('discHint');

NAV.forEach((n, i) => {
  const a = (FAN_A0 - FAN_STEP * i) * Math.PI / 180;
  const dx = Math.cos(a) * FAN_R;
  const dy = Math.sin(a) * FAN_R;

  const blob = document.createElement('div');
  blob.className = 'blob';
  blob.style.setProperty('--c1', n.c[0]);
  blob.style.setProperty('--c2', n.c[1]);
  blob.style.setProperty('--c3', n.c[2]);
  gooWrap.appendChild(blob);

  const ico = document.createElement('button');
  ico.className = 'ico';
  ico.type = 'button';
  ico.dataset.k = n.key;
  ico.setAttribute('aria-label', n.zh);
  ico.innerHTML = '<svg viewBox="0 0 24 24">' + ICONS[n.ico] + '</svg>' +
                  '<span class="lock"><svg viewBox="0 0 24 24">' + ICONS.lock + '</svg></span>';
  if (!can(n.key)) { ico.classList.add('locked'); blob.classList.add('locked'); }
  icoWrap.appendChild(ico);

  items[n.key] = { blob, ico, dx, dy, zh:n.zh, en:n.en };

  ico.addEventListener('click', e => {
    e.stopPropagation();
    if (n.kind === 'action') {            // 退出登录：先收菜单再跳转，避免动画被页面卸载打断
      closeNav(() => { location.href = '/logout'; });
      return;
    }
    if (!can(n.key)) { showToast('您的角色权限不能查看此项目'); return; }
    closeNav();
    /* 无 GSAP 的静态兜底模式：点完球要把扇形收起来，否则会一直浮在面板上挡操作 */
    if (!HAS_GSAP && typeof window.__navStatic === 'function') window.__navStatic(false);
    openPanel(n.key);
  });

  ico.addEventListener('mouseenter', () => { if (navOpen) hoverItem(n.key, true); });
  ico.addEventListener('mouseleave', () => { if (navOpen) hoverItem(n.key, false); });
});

/* 点击 MENU 圆盘本体：开 / 关 */
const discHit = document.createElement('button');
discHit.className = 'ico';
discHit.type = 'button';
discHit.setAttribute('aria-label', 'MENU');
discHit.style.cssText = 'width:104px;height:104px;pointer-events:auto;z-index:2';
discHit.addEventListener('click', e => {
  e.stopPropagation();
  if (!HAS_GSAP) return;          // 静态模式由 NOANIM 分支的 onclick 负责开合
  toggleNav();
});
icoWrap.appendChild(discHit);

/* ---- 面板底注：统一在脚本里插入，避免 6 个面板各写一遍 ---- */
const FOOT_SRC = {
  dashboard:   '数据来源 v_stock_value / v_part_stock / requisition',
  master:      '数据来源 part / warehouse / parts_category / supplier / supply / bom',
  purchase:    '数据来源 purchase_order / purchase_item / supply',
  requisition: '数据来源 requisition / req_item，发料调用 sp_issue_requisition',
  stock:       '数据来源 v_part_stock，盘点调用 sp_adjust_stock',
  report:      '数据来源 v_stock_value / v_consumption_monthly',
  ai:          '数据来源 ai_request_log / ai_suggestion / v_ai_stock_overview（只读）',
};
document.querySelectorAll('.panel').forEach(p => {
  const f = document.createElement('div');
  f.className = 'panel-foot';
  f.innerHTML = '<span>MYSQL 8.0.36 · INNODB · UTF8MB4</span><span>' +
                (FOOT_SRC[p.dataset.k] || '') + '</span>';
  p.appendChild(f);
});

/* ==========================================================================
   2. 布局：圆心 = 右上角往内 (72, 72)
   ========================================================================== */
function layout() {
  MX = window.innerWidth - 104;
  MY = 104;

  const halfD = DISC_CLOSED / 2, halfB = BLOT / 2;
  [discBlob, discRing, discTxt, discHit].forEach(el => {
    el.style.left = (MX - halfD) + 'px';
    el.style.top  = (MY - halfD) + 'px';
  });
  const g = document.getElementById('discGlow');
  if (g) { g.style.left = (MX - 180) + 'px'; g.style.top = (MY - 180) + 'px'; }

  NAV.forEach(n => {
    const it = items[n.key];
    [it.blob, it.ico].forEach(el => {
      el.style.left = (MX - halfB) + 'px';
      el.style.top  = (MY - halfB) + 'px';
    });
  });
}

/* ==========================================================================
   3. 液态玻璃展开 / 收起
   ========================================================================== */
function openNav() {
  if (navOpen) return;
  navOpen = true;
  hoverKey = null;
  /* 关键：如果上一次"收起"还没播完就又被点开，先把那条时间线杀掉，
     否则它播到结尾会把刚展开的球全部设成透明 —— 表现就是"点了先出来又没了" */
  if (navTl) { navTl.kill(); navTl = null; }
  document.body.classList.add('nav-open');   // 顺手把 6 个球的 pointer-events 一起打开
  const scrim = document.getElementById('navScrim');
  scrim.classList.add('on');
  gsap.to(scrim, { autoAlpha: 1, duration: .3, ease: 'power2.out', overwrite: true });

  NAV.forEach(n => { const it = items[n.key]; gsap.killTweensOf([it.blob, it.ico]); });

  /* 圆盘 + 描边 + 点击热区一起放大（热区不跟着放大的话，点大盘边缘会"没反应"） */
  gsap.to(discBlob, { scale: DISC_OPEN_SCALE, ...FX.disc, overwrite: true });
  gsap.to(discRing, { scale: DISC_OPEN_SCALE, ...FX.disc, overwrite: true });
  gsap.to(discHit,  { scale: DISC_OPEN_SCALE, ...FX.disc, overwrite: true });

  /* MENU 字样先撤；提示语延后出现，且只有"确实没在悬停"时才出 */
  gsap.to(discWord, { opacity: 0, scale: .86, duration: .16, ease: 'power2.in', overwrite: true });
  gsap.set(discHint, { opacity: 0 });
  gsap.delayedCall(.45, () => {
    if (navOpen && !hoverKey) gsap.to(discHint, { opacity: 1, duration: .35, overwrite: true });
  });

  /* 6 个球：从圆心"胀"出来，goo 会让它们和圆盘连成一片 */
  NAV.forEach((n, i) => {
    const it = items[n.key];
    const d = i * FX.bubble.stagger;
    const from = { x: 0, y: 0, scale: FX.bubble.fromScale, opacity: 0 };
    const to   = { x: it.dx, y: it.dy, scale: 1, opacity: 1,
                   duration: FX.bubble.duration, ease: FX.bubble.ease, delay: d, overwrite: true };
    gsap.fromTo(it.blob, from, to);
    gsap.fromTo(it.ico,  from, to);
  });
}

function closeNav(after) {
  if (!navOpen) { if (after) after(); return; }
  navOpen = false;
  hoverKey = null;
  if (navTl) { navTl.kill(); navTl = null; }
  document.body.classList.remove('nav-open');
  const scrim = document.getElementById('navScrim');
  scrim.classList.remove('on');
  gsap.to(scrim, { autoAlpha: 0, duration: .26, ease: 'power2.in', overwrite: true });
  resetDiscLabel();

  const back = { duration: .42, ease: 'power3.in', overwrite: true };
  gsap.to(discBlob, { scale: 1, ...back });
  gsap.to(discRing, { scale: 1, ...back });
  gsap.to(discHit,  { scale: 1, ...back });
  gsap.to(discWord, { opacity: 1, scale: 1, duration: .3, delay: .14, ease: 'power2.out', overwrite: true });

  /* 倒序吸回圆心；结束时强制复位一次，杜绝"收回后还剩一个小圆" */
  navTl = gsap.timeline({
    onComplete: () => {
      NAV.forEach(n => {
        const it = items[n.key];
        gsap.set([it.blob, it.ico], { x: 0, y: 0, scale: .18, opacity: 0 });
      });
      navTl = null;
      if (after) after();
    }
  });
  for (let i = NAV.length - 1; i >= 0; i--) {
    const it = items[NAV[i].key];
    gsap.killTweensOf([it.blob, it.ico]);
    navTl.to([it.blob, it.ico], {
      x: 0, y: 0, scale: .18, opacity: 0,
      duration: .38, ease: 'back.in(1.9)'
    }, (NAV.length - 1 - i) * 0.032);
  }
}

function toggleNav() { navOpen ? closeNav() : openNav(); }

/* 鼠标悬停某个业务球：圆盘里显示它的名字 + 球体放大 */
function hoverItem(key, on) {
  const it = items[key];
  if (!it) return;
  hoverKey = on ? key : null;

  gsap.to([it.blob, it.ico], {
    scale: on ? 1.32 : 1, duration: .4,
    ease: on ? 'back.out(2.4)' : 'power2.out', overwrite: 'auto'
  });

  if (on) {
    const allowed = can(key);
    discLabel.innerHTML = it.zh + '<small>' + it.en + (allowed ? '' : ' · 无权限') + '</small>';
    gsap.to(discHint, { opacity: 0, duration: .12, overwrite: true });
    gsap.to(discWord, { opacity: 0, duration: .12, overwrite: true });
    gsap.to(discLabel, { opacity: 1, duration: .2, ease: 'power2.out', overwrite: true });
  } else {
    gsap.to(discLabel, { opacity: 0, duration: .12, overwrite: true });
    gsap.to(discHint, { opacity: navOpen ? 1 : 0, duration: .18, overwrite: true });
    gsap.to(discWord, { opacity: navOpen ? 0 : 1, duration: .18, overwrite: true });
  }
}
function resetDiscLabel() {
  gsap.set(discLabel, { opacity: 0 });
  discLabel.innerHTML = '';
  gsap.to(discHint, { opacity: 0, duration: .12, overwrite: true });
}

/* 点空白处收起 */
document.getElementById('navScrim').addEventListener('click', () => closeNav());

/* ==========================================================================
   4. 业务面板：从屏幕正中弹性铺满
   ========================================================================== */
function openPanel(key) {
  const panel = document.querySelector('.panel[data-k="' + key + '"]');
  if (!panel) return;
  /* 同一个模块再点一次：只把菜单收起来，不重播入场（否则会"闪一下像消失了"） */
  if (activePanel === panel && panel.style.display !== 'none') return;

  /* 关键修复：先把"旧的"抓成本地常量。
     以前这里读的是 activePanel，但下面几行就把 activePanel 指向新面板了，
     于是旧面板的 onComplete 会把【新面板】display:none —— 这就是"切过去闪一下就没"的元凶。 */
  const prev = activePanel;
  if (prev && prev !== panel) {
    gsap.killTweensOf(prev);
    gsap.to(prev, {
      ...FX.panelOut.to, overwrite: true,
      onComplete: () => { prev.classList.remove('on'); prev.style.display = 'none'; }
    });
  }

  activePanel = panel;
  panel.classList.add('on');
  panel.style.display = 'flex';
  document.body.classList.add('panel-on');   // 面板打开时收起欢迎层，避免半透叠影

  if (!HAS_GSAP) {                       // 断网 / 无 GSAP：直接显示，不做动效
    panel.style.opacity = 1;
    panel.style.transform = 'none';
    loadPanel(key);
    return;
  }

  gsap.killTweensOf(panel);
  gsap.fromTo(panel, { ...FX.panelIn.from }, {
    ...FX.panelIn.to, overwrite: true,
    onComplete: () => { gsap.set(panel, { clearProps: 'transform' }); }
  });

  /* 面板里的小元素跟着浮上来 */
  const kids = panel.querySelectorAll('.kpi, .card, .tabs .tab');
  if (kids.length) {
    gsap.killTweensOf(kids);
    gsap.fromTo(kids, { ...FX.kid.from }, { ...FX.kid.to, overwrite: true });
  }

  /* 报表 / 总览 的条形图 */
  const fills = panel.querySelectorAll('.fill');
  if (fills.length) {
    fills.forEach(f => { f.style.width = '0%'; });
    gsap.to(fills, { width: (i, t) => t.dataset.w + '%', ...FX.fill, overwrite: true });
  }

  /* 拉真实数据（失败时表格里显示错误，不影响界面本身） */
  loadPanel(key);
}

function closePanel() {
  if (!activePanel) return;
  const p = activePanel;
  activePanel = null;
  document.body.classList.remove('panel-on');
  if (!HAS_GSAP) { p.classList.remove('on'); p.style.display = 'none'; return; }
  gsap.killTweensOf(p);
  gsap.to(p, {
    ...FX.panelOut.to, overwrite: true,
    onComplete: () => { p.classList.remove('on'); p.style.display = 'none'; }
  });
}

document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (navOpen) { closeNav(); return; }
  if (activePanel) closePanel();
});

/* ==========================================================================
   5. 权限提示
   ========================================================================== */
let toastTl = null;
function showToast(msg) {
  const t = document.getElementById('toast');
  document.getElementById('toastMsg').textContent = msg;
  t.classList.add('on');
  if (toastTl) toastTl.kill();
  if (!HAS_GSAP) { setTimeout(() => t.classList.remove('on'), 2600); return; }
  gsap.set(t, { xPercent: -50, y: 18, opacity: 0 });
  toastTl = gsap.timeline()
    .to(t, { opacity: 1, y: 0, duration: .34, ease: 'back.out(2)' })
    .to({}, { duration: 2.2 })
    .to(t, { opacity: 0, y: 12, duration: .3, ease: 'power2.in',
             onComplete: () => t.classList.remove('on') });
}

/* ==========================================================================
   6. 欢迎页内容（角色 / 权限矩阵）
   ========================================================================== */
function renderWelcome() {
  document.getElementById('wlName').textContent = ROLE.greet;
  document.getElementById('wlRole').innerHTML =
    '<span class="tag">角色 <b>' + ROLE.zh + '</b></span>' +
    '<span class="tag">数据范围 <b>' + ROLE.scope + '</b></span>' +
    '<span class="tag">可用模块 <b>' + ROLE.allow.length + ' / ' + MODULES.length + '</b></span>' +
    '<span class="note">' + ROLE.en + ' · 权限来自 sys_role / sys_user</span>';

  const list = document.getElementById('wlPermList');
  list.innerHTML = MODULES.map(n => {
    const ok = can(n.key);
    return '<div class="perm-row' + (ok ? '' : ' no') + '">' +
             '<span class="bar"></span>' +
             '<span class="nm">' + n.zh + '</span>' +
             '<span class="en">' + n.en + '</span>' +
             '<span class="st ' + (ok ? 'ok' : 'no') + '">' + (ok ? '可访问' : '受限') + '</span>' +
           '</div>';
  }).join('');

  document.getElementById('wlPermFoot').innerHTML =
    'MENU 里另有「AI 助手」（选做，只读样例，本期仅留接口）与「退出登录」。<br>' +
    '受限模块带锁定标记，点击会提示权限不足；真正的拦截发生在接口层与数据库 GRANT，' +
    '前端隐藏不作为安全手段。';
}

/* ==========================================================================
   7. 启动：橙幕揭开 → 各元素入场
   ========================================================================== */
const veil = document.getElementById('veil');
const wv = { v: 0 };
const paintVeil = () => veil.style.setProperty('--wipe', wv.v.toFixed(2) + 'deg');

function boot() {
  layout();
  renderWelcome();

  /* 这些容器 CSS 里是 opacity:0，先显形，再让子元素从 0 淡入 */
  gsap.set(['#wlPerm', '.wl-eyebrow', '.wl-role', '.wl-hint'], { opacity: 1 });
  document.getElementById('brand').style.opacity = 1;
  gsap.set(discBlob, { scale: 1 });
  gsap.set(discRing, { scale: 1 });
  gsap.set(discHit, { scale: 1 });
  gsap.set(discWord, { opacity: 1, scale: 1 });
  gsap.set(discLabel, { opacity: 0 });
  NAV.forEach(n => {
    const it = items[n.key];
    gsap.set([it.blob, it.ico], { x: 0, y: 0, scale: .18, opacity: 0 });
  });

  const tl = gsap.timeline({ defaults: { ease: 'power3.out' } });

  /* 橙幕：0° → 90°（橙色退回右上角），与登录页的擦除同一套语言 */
  tl.to(wv, { v: 90, duration: .95, ease: 'power2.inOut', onUpdate: paintVeil }, 0)
    .set(veil, { display: 'none' }, 0.96);

  tl.from('.brand', { y: -14, opacity: 0, duration: .55 }, .35)
    .from('.wl-eyebrow', { y: 10, opacity: 0, duration: .5 }, .45)
    .from('#wlPerm', { y: 18, opacity: 0, duration: .65 }, .5)
    .to('#wlLine', { scaleX: 1, duration: .8, ease: 'power2.inOut' }, .55);

  /* 标题拆字 */
  const title = document.getElementById('wlGreet');
  let chars = null;
  if (window.SplitText) {
    const sp = new SplitText(title, { type: 'chars' });
    chars = sp.chars;
  }
  if (chars && chars.length) {
    tl.from(chars, { y: 26, opacity: 0, duration: .6, stagger: .045 }, .55);
  } else {
    tl.from(title, { y: 20, opacity: 0, duration: .55 }, .55);
  }
  tl.from('#wlName', { y: 30, opacity: 0, duration: .75, ease: 'power3.out' }, .72)
    .from('#wlRole .tag', { y: 12, opacity: 0, duration: .4, stagger: .07 }, .95)
    .from('#wlRole .note', { opacity: 0, duration: .4 }, 1.1)
    .from('#wlHint', { opacity: 0, y: 10, duration: .5 }, 1.2)
    .from('#wlPermList .perm-row', { x: 12, opacity: 0, duration: .35, stagger: .05 }, .9)
    .from('#wlPermFoot', { opacity: 0, duration: .5 }, 1.35);

  return tl;
}

/* ==========================================================================
   8. 启动 / 调试入口
   ?demo=nav            展开 MENU
   ?demo=panel:purchase 直接打开某个业务面板
   ?gt=2.1              把 GSAP 全局时间线定格在 2.1s（截图用）
   ?noanim=1            关掉全部动效
   ?role=buyer          换角色看权限差异
   ========================================================================== */
window.addEventListener('resize', () => {
  if (navTl) { navTl.kill(); navTl = null; }
  if (navOpen) { navOpen = false; document.body.classList.remove('nav-open'); }
  gsap.set([discBlob, discRing, discHit], { scale: 1 });
  layout();
});

if (NOANIM || !HAS_GSAP) {
  document.documentElement.classList.add('no-anim');
  layout(); renderWelcome();
  veil.style.display = 'none';
  document.getElementById('brand').style.opacity = 1;
  /* 静态兜底：球摆在扇形位置，但默认收起。
     没有 GSAP 时不能用动画开合，就退化成「点 MENU 显示 / 点球隐藏」，
     否则 8 个球会一直浮在面板上方挡住点击。 */
  const setStatic = on => {
    document.body.classList.toggle('nav-open', on);
    NAV.forEach(n => {
      const it = items[n.key];
      const tr = 'translate(' + it.dx + 'px,' + it.dy + 'px)';
      [it.blob, it.ico].forEach(el => {
        el.style.transition = 'opacity .18s linear';
        el.style.transform = tr;
        el.style.opacity = on ? 1 : 0;
        el.style.pointerEvents = on ? 'auto' : 'none';
      });
    });
  };
  setStatic(false);
  window.__navStatic = setStatic;
  discHit.onclick = e => { e.stopPropagation(); setStatic(!document.body.classList.contains('nav-open')); };

  /* 无动效时也支持 ?demo=panel:xxx / ?demo=nav（截图 / 离线演示用） */
  const demo0 = qs.get('demo');
  if (demo0 === 'nav') setStatic(true);
  else if (demo0 && demo0.indexOf('panel:') === 0) openPanel(demo0.split(':')[1]);
} else {
  const demo = qs.get('demo');
  const at = qs.has('at') ? parseFloat(qs.get('at')) : 0;
  const trigger = () => {
    if (demo === 'nav') openNav();
    else if (demo === 'toast') showToast('您的角色权限不能查看此项目');
    else if (demo && demo.indexOf('panel:') === 0) openPanel(demo.split(':')[1]);
  };

  boot();

  if (demo) {
    if (at > 0) gsap.delayedCall(at, trigger); else trigger();
  }
  if (qs.get('hover')) {
    gsap.delayedCall((demo ? at : 0) + 1.9, () => { if (navOpen) hoverItem(qs.get('hover'), true); });
  }
  if (qs.has('gt')) {
    gsap.delayedCall(parseFloat(qs.get('gt')), () => gsap.globalTimeline.pause());
  }
}

/* 供外部脚本 / 控制台调试 */
window.APP = {
  openNav, closeNav, toggleNav, openPanel, closePanel,
  get state() { return { navOpen, panel: activePanel && activePanel.dataset.k, role: roleKey, MX, MY }; }
};