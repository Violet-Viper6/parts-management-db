/* ==========================================================================
   阶段 4 · 面板数据接入层（panels.js）
   --------------------------------------------------------------------------
   职责：把 6 个业务面板从"静态假数据"换成真实数据库数据。
   - 读：一律走 /api/*（后端再查视图）
   - 写：主数据/单据走 /api/*；库存改动由后端调存储过程
   - 本文件不写 SQL，也不碰 part_stock / stock_log
   ========================================================================== */
const $  = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const S = window.__SESSION__ || { perms: [], wperms: [] };
const hasPerm = p => (S.wperms || []).indexOf(p) !== -1;

/* ---------------- 表头排序（点击切换 升序 → 降序 → 取消） ---------------- */
const SORT = {};   // tab -> { key, dir }

function paintSort(tab) {
  const st = SORT[tab] || {};
  $$('th[data-sort-tab="' + tab + '"]').forEach(th => {
    const on = th.dataset.sortKey === st.key;
    th.classList.toggle('on', on);
    const ar = th.querySelector('.ar');
    if (ar) ar.textContent = on ? (st.dir === 'desc' ? '▼' : '▲') : '';
  });
}

document.addEventListener('click', e => {
  const th = e.target.closest('th[data-sort-key]');
  if (!th) return;
  const tab = th.dataset.sortTab, key = th.dataset.sortKey;
  const st = SORT[tab] || (SORT[tab] = { key: '', dir: 'asc' });
  if (st.key !== key) { st.key = key; st.dir = 'asc'; }        // 换列 → 从升序开始
  else if (st.dir === 'asc') { st.dir = 'desc'; }              // 同列 → 降序
  else { st.key = ''; st.dir = 'asc'; }                        // 再点 → 取消
  paintSort(tab);
  if (tab === 'parts') renderParts(OPT || { categories: [] });
  else if (tab === 'supplies') renderSupplies();
  else if (tab === 'stock') loadStockRows();
  else if (tab === 'categories') renderCategories(OPT || { categories: [] });
});


/* ---------------- 基础工具 ---------------- */
async function API(path, opt = {}) {
  const cfg = { credentials: 'same-origin', ...opt };
  if (cfg.body && typeof cfg.body === 'object') {
    cfg.headers = { ...(cfg.headers || {}), 'Content-Type': 'application/json' };
    cfg.body = JSON.stringify(cfg.body);
  }
  const r = await fetch(path, cfg);
  if (r.status === 401) { location.href = '/login'; throw new Error('登录已过期'); }
  let j = null;
  try { j = await r.json(); } catch (e) { throw new Error('接口返回异常（HTTP ' + r.status + '）'); }
  if (j.code !== 0) throw new Error(j.msg || '操作失败');
  // 任何写操作成功后，把下拉选项缓存作废：下一次打开表单/面板会重新拉 /api/options，
  // 避免"刚加的供应商/零件/仓库在别的页面选不到"（选项缓存跨页面不失效的老问题）
  if ((cfg.method || 'GET').toUpperCase() !== 'GET') OPT = null;
  // 列表接口会把"总条数"放在 X-Total 响应头里（JSON 主体保持数组不变）
  const d = j.data;
  const tot = r.headers.get('X-Total');
  if (tot != null && d && typeof d === 'object') {
    try { Object.defineProperty(d, '__total', { value: Number(tot), enumerable: false }); } catch (e) { /* 冻结对象忽略 */ }
  }
  return d;
}
const money = v => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = v => Number(v || 0).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const todayStr = () => new Date().toISOString().slice(0, 10);

const ST_CLASS = {
  '待审核': 'wait', '已驳回': 'off', '已发料': 'ok', '已冲销': 'off',
  '已下单': 'wait', '部分到货': 'wait', '已到货': 'ok', '已取消': 'off', '已拒收': 'off', '草稿': 'off',
  '启用': 'ok', '停用': 'off', '是': 'warn', '否': 'ok'
};
const badge = s => '<span class="st ' + (ST_CLASS[s] || 'off') + '">' + esc(s) + '</span>';
const emptyRow = (n, t) => '<tr><td colspan="' + n + '" class="empty">' + (t || '暂无数据') + '</td></tr>';

function toast(msg) {
  if (typeof showToast === 'function') showToast(msg);
  else console.warn(msg);
}

/* ---------------- 弹窗 ---------------- */
let modalCtx = null;   // { onOk, onCancel }
function openModal(title, bodyHtml, onOk, okText, onCancel) {
  $('#modalTitle').textContent = title;
  $('#modalBody').innerHTML = bodyHtml;
  $('#modalOk').textContent = okText || '确定';
  $('#modalOk').disabled = false;
  $('#modalOk').classList.remove('btn-danger');
  $('#modalScrim').classList.add('on');
  requestAnimationFrame(() => $('#modalScrim').classList.add('show'));
  modalCtx = { onOk, onCancel };
}
function closeModal(reason) {
  const ctx = modalCtx;
  $('#modalScrim').classList.remove('show');
  setTimeout(() => $('#modalScrim').classList.remove('on'), 180);
  modalCtx = null;
  if (reason !== 'ok' && ctx && ctx.onCancel) ctx.onCancel();
}

/* 自研确认弹窗：替代浏览器原生 confirm()
   返回 Promise<boolean>；取消 / 点遮罩 / 点 × 都返回 false */
function askConfirm(opts) {
  return new Promise(resolve => {
    const body =
      '<div class="confirm-body"><p>' + esc(opts.text || '') + '</p>' +
      (opts.note ? '<p class="confirm-note">' + esc(opts.note) + '</p>' : '') + '</div>';
    openModal(opts.title || '确认操作', body,
      async () => { resolve(true); },
      opts.okText || '确认',
      () => { resolve(false); });
    if (opts.danger) {
      $('#modalOk').classList.add('btn-danger');
      setTimeout(() => { const c = $('#modalCancel'); if (c) c.focus(); }, 30);
    }
  });
}
function formVals(root) {
  const o = {};
  root.querySelectorAll('[name]').forEach(el => {
    o[el.name] = el.type === 'checkbox' ? el.checked : el.value;
  });
  return o;
}
function field(label, inner, cls) {
  return '<label class="f' + (cls ? ' ' + cls : '') + '"><span>' + label + '</span>' + inner + '</label>';
}
function input(name, value, type, extra) {
  return '<input class="q" name="' + name + '" type="' + (type || 'text') + '" value="' +
    esc(value == null ? '' : value) + '" ' + (extra || '') + '>';
}
function select(name, opts, value, extra) {
  const body = opts.map(o => '<option value="' + esc(o.v) + '"' +
    (String(o.v) === String(value) ? ' selected' : '') + '>' + esc(o.t) + '</option>').join('');
  return '<select class="q" name="' + name + '" ' + (extra || '') + '>' + body + '</select>';
}

/* ---------------- 下拉选项缓存 ---------------- */
let OPT = null;
async function loadOptions(force) {
  if (!OPT || force) OPT = await API('/api/options');
  return OPT;
}

/* ==========================================================================
   ① 总览
   ========================================================================== */
/* ---------------- 点阵数字（总览用） ----------------
   5×7 圆点拼数字；同字符不重建，只有变化的字符逐点亮起（对应"仅变化点位过渡"） */
const GLYPHS = {
  '0': ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
  '1': ['00100', '01100', '00100', '00100', '00100', '00100', '01110'],
  '2': ['01110', '10001', '00001', '00010', '00100', '01000', '11111'],
  '3': ['11111', '00010', '00100', '00010', '00001', '10001', '01110'],
  '4': ['00010', '00110', '01010', '10010', '11111', '00010', '00010'],
  '5': ['11111', '10000', '11110', '00001', '00001', '10001', '01110'],
  '6': ['00110', '01000', '10000', '11110', '10001', '10001', '01110'],
  '7': ['11111', '00001', '00010', '00100', '01000', '01000', '01000'],
  '8': ['01110', '10001', '10001', '01110', '10001', '10001', '01110'],
  '9': ['01110', '10001', '10001', '01111', '00001', '00010', '01100'],
};
const num2 = v => Number(v || 0).toLocaleString('zh-CN',
  { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function dotNumber(el, text) {
  if (!el) return;
  const s = String(text);
  el.setAttribute('aria-label', s);
  const chars = s.split('');

  while (el.childElementCount > chars.length) el.lastElementChild.remove();
  while (el.childElementCount < chars.length) el.appendChild(document.createElement('span'));

  chars.forEach((ch, i) => {
    const node = el.children[i];
    if (node.dataset.ch === ch) return;      // 同一个字符：保持原样
    node.dataset.ch = ch;
    node.className = '';
    node.innerHTML = '';
    node.removeAttribute('style');

    const g = GLYPHS[ch];
    if (!g) {
      if (ch === ',') node.className = 'dn-gap';
      else if (ch === '.') node.className = 'dn-p';
      else if (ch === '¥') { node.className = 'dn-sym'; node.textContent = '¥'; }
      else node.className = 'dn-gap';
      return;
    }

    node.className = 'dn-d';
    const frag = document.createDocumentFragment();
    for (let r = 0; r < 7; r++) {
      for (let c = 0; c < 5; c++) {
        const dot = document.createElement('i');
        dot.className = 'dn-dot';
        if (g[r][c] === '1') {
          dot.dataset.lit = '1';
          dot.style.transitionDelay = ((r * 5 + c) * 6) + 'ms';
        }
        frag.appendChild(dot);
      }
    }
    node.appendChild(frag);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      node.querySelectorAll('[data-lit]').forEach(x => x.classList.add('on'));
    }));
  });
}

async function loadDashboard() {
  const d = await API('/api/dashboard/summary');
  $('#dashYm').textContent = d.ym;
  $('#dbPeriod').textContent = d.ym;
  $('#dbCostYm').textContent = d.ym;
  $('#dbUpdated').textContent = new Date().toLocaleTimeString('zh-CN',
    { hour: '2-digit', minute: '2-digit', second: '2-digit' });

  dotNumber($('#dnStockValue'), '¥' + num2(d.stock_value));
  dotNumber($('#dnBelow'), String(d.below));
  dotNumber($('#dnPending'), String(d.pending));
  dotNumber($('#dnCost'), '¥' + num2(d.month_cost));

  // 流水面板由后端 flow_allowed + 会话权限共同驱动；无权限显示锁定，不显示空表。
  const flowAllowed = d.flow_allowed === true && hasPerm('stock_log.read');
  $('#dashFlowTable').style.display = flowAllowed ? '' : 'none';
  $('#dashFlowLock').style.display = flowAllowed ? 'none' : 'block';
  $('#dashFlow').innerHTML = !flowAllowed ? '' : (d.flow.length ? d.flow.map(r => {
    const q = Number(r.change_qty);
    return '<tr><td class="m">' + esc(r.t) + '</td>' +
      '<td><span class="code">' + esc(r.part_code) + '</span> ' + esc(r.part_name) + '</td>' +
      '<td>' + esc(r.change_type) + '</td>' +
      '<td class="r" style="color:' + (q < 0 ? '#ff7a5c' : '#5ce39a') + '">' +
      (q > 0 ? '+' : '') + num(q) + '</td>' +
      '<td class="m">' + esc(r.operator) + '</td></tr>';
  }).join('') : emptyRow(5));

  $('#dashTodo').innerHTML = d.todo.length ? d.todo.map((r, i) =>
    '<li><span class="no">' + String(i + 1).padStart(2, '0') + '</span>' +
    '<span class="tx"><b>' + esc(r.req_no) + '</b><span>' +
    esc(r.work_order_no || r.equipment_no || '—') + ' · ' + esc(r.requester) +
    ' · ' + money(r.total_amount) + '</span></span>' + badge(r.status) + '</li>'
  ).join('') : '<li class="empty">暂无待审核领用</li>';

  $('#dashAlerts').innerHTML = d.alerts.length ? d.alerts.map(r =>
    '<tr><td class="code">' + esc(r.part_code) + '</td><td>' + esc(r.part_name) + '</td>' +
    '<td class="r">' + num(r.quantity) + ' ' + esc(r.unit) + '</td>' +
    '<td class="r">' + num(r.safety_stock) + ' ' + esc(r.unit) + '</td>' +
    '<td class="r" style="color:#ffb020">−' + num(r.gap) + ' ' + esc(r.unit) + '</td></tr>'
  ).join('') : emptyRow(5, '没有低于安全库存的零件');

  const mx = Number(d.top_max) || 1;
  $('#dashTop').innerHTML = d.top.length ? d.top.map(r => {
    const w = Math.max(3, Number(r.qty) / mx * 100);
    return '<li><div class="lbl"><span>' + esc(r.part_name) + '</span>' +
      '<span>' + num(r.qty) + ' ' + esc(r.unit) + '</span></div>' +
      '<div class="track"><div class="fill" data-w="' + w.toFixed(1) + '"></div></div></li>';
  }).join('') : '<li class="empty">本月还没有已发料的领用</li>';

  // 长条：先归零，再在下一帧长出来（轻量、只动 width）
  requestAnimationFrame(() => {
    $$('#dashTop .fill').forEach(f => { f.style.width = (f.dataset.w || 0) + '%'; });
  });
}

/* ==========================================================================
   ② 基础数据（6 档 · 切换由纯 CSS 完成，JS 只负责取数与渲染）
   - 6 个 pane 一次性渲染好，radio 决定谁可见（见 app.css 的 .seg）
   - 写操作成功后整体重渲染；当前选中的档位不会丢（radio 状态在 DOM 里）
   ========================================================================== */
async function loadMaster() {
  const o = await loadOptions();
  await Promise.all([
    renderParts(o), renderWarehouses(), renderCategories(o),
    renderSuppliers(), renderSupplies(), renderBom(o),
  ]);
  applyMasterPerms();
}

/* 主数据写按钮由服务端能力清单驱动：供应价用 supply.write，其余用 master.write。 */
function masterTabWritable(tab) {
  return hasPerm(tab === 'supplies' ? 'supply.write' : 'master.write');
}
function applyMasterPerms() {
  $$('#masterPanes [data-act][data-tab]').forEach(el => {
    el.style.display = masterTabWritable(el.dataset.tab) ? '' : 'none';
  });
}

async function renderParts(o) {
  const kw = ($('#kwParts').value || '').trim();
  const cat = $('#catParts').value;
  const q = [];
  if (kw) q.push('keyword=' + encodeURIComponent(kw));
  if (cat) q.push('category_id=' + cat);
  const st = SORT.parts;
  if (st && st.key) { q.push('sort=' + st.key); q.push('dir=' + st.dir); }
  const rows = await API('/api/parts' + (q.length ? '?' + q.join('&') : ''));
  const total = rows.__total;
  $('#cntParts').textContent = (total != null && total > rows.length)
    ? rows.length + ' 条 / 共 ' + total + ' 条（已截断，请用搜索或排序缩小）'
    : rows.length + ' 条';
  paintSort('parts');

  $('#rowsParts').innerHTML = rows.length ? rows.map(p =>
    '<tr><td class="code">' + esc(p.part_code) + '</td><td>' + esc(p.part_name) + '</td>' +
    '<td class="m">' + esc(p.spec || '—') + '</td><td class="m">' + esc(p.unit) + '</td>' +
    '<td class="r">' + num(p.safety_stock) + '</td><td class="r">' + money(p.unit_price) + '</td>' +
    '<td class="m">' + esc(p.cat_name) + '</td><td>' + badge(p.status == 1 ? '启用' : '停用') + '</td>' +
    '<td class="act"><a data-act="edit" data-tab="parts" data-id="' + p.id + '">编辑</a>' +
    '<a data-act="toggle" data-tab="parts" data-id="' + p.id + '" data-to="' + (p.status == 1 ? 0 : 1) + '">' +
    (p.status == 1 ? '停用' : '启用') + '</a></td></tr>'
  ).join('') : emptyRow(9);

  const catSel = $('#catParts');
  const keepCat = catSel.value;
  // 每次渲染都按最新类别重建（以前用 dataset.built 只建一次，新增类别后这个筛选下拉不会更新）
  catSel.innerHTML = '<option value="">全部类别</option>' + o.categories.map(c =>
    '<option value="' + c.id + '">' + esc((c.level == 2 ? '└ ' : '') + c.cat_name) + '</option>').join('');
  if (keepCat && Array.prototype.some.call(catSel.options, x => x.value === keepCat)) catSel.value = keepCat;
}

async function renderWarehouses() {
  const rows = await API('/api/warehouses');
  $('#cntWh').textContent = rows.length;
  $('#rowsWh').innerHTML = rows.length ? rows.map(w =>
    '<tr><td class="code">' + esc(w.wh_code) + '</td><td>' + esc(w.wh_name) + '</td>' +
    '<td class="m">' + esc(w.keeper_name || '—') + '</td>' +
    '<td class="m">' + esc(w.address || '—') + '</td>' +
    '<td>' + badge(w.status == 1 ? '启用' : '停用') + '</td>' +
    '<td class="act"><a data-act="edit" data-tab="warehouses" data-id="' + w.id + '">编辑</a>' +
    '<a data-act="toggle" data-tab="warehouses" data-id="' + w.id + '" data-to="' + (w.status == 1 ? 0 : 1) + '">' +
    (w.status == 1 ? '停用' : '启用') + '</a></td></tr>'
  ).join('') : emptyRow(6);
}

async function renderCategories(o) {
  const q = [];
  const st = SORT.categories;
  if (st && st.key) { q.push('sort=' + st.key); q.push('dir=' + st.dir); }
  const rows = await API('/api/categories' + (q.length ? '?' + q.join('&') : ''));
  $('#cntCat').textContent = rows.length;
  paintSort('categories');
  const nm = id => (rows.find(c => c.id == id) || {}).cat_name || '—';
  $('#rowsCat').innerHTML = rows.length ? rows.map(c =>
    '<tr><td class="code">' + esc(c.cat_code) + '</td>' +
    '<td>' + (c.level == 2 ? '└ ' : '') + esc(c.cat_name) + '</td>' +
    '<td class="m">' + (c.level == 1 ? '一级' : '二级') + '</td>' +
    '<td class="m">' + esc(c.parent_id ? nm(c.parent_id) : '—') + '</td>' +
    '<td class="r">' + c.sort_no + '</td>' +
    '<td class="act"><a data-act="edit" data-tab="categories" data-id="' + c.id + '">编辑</a>' +
    '<a data-act="del" data-tab="categories" data-id="' + c.id + '">删除</a></td></tr>'
  ).join('') : emptyRow(6);
  void o;
}

async function renderSuppliers() {
  const rows = await API('/api/suppliers');
  $('#cntSup').textContent = rows.length;
  $('#rowsSup').innerHTML = rows.length ? rows.map(s =>
    '<tr><td class="code">' + esc(s.supplier_code) + '</td><td>' + esc(s.supplier_name) + '</td>' +
    '<td class="m">' + esc(s.contact_person || '—') + '</td><td class="m">' + esc(s.phone || '—') + '</td>' +
    '<td class="r">' + s.credit_level + ' 级</td><td>' + badge(s.status == 1 ? '启用' : '停用') + '</td>' +
    '<td class="act"><a data-act="edit" data-tab="suppliers" data-id="' + s.id + '">编辑</a>' +
    '<a data-act="toggle" data-tab="suppliers" data-id="' + s.id + '" data-to="' + (s.status == 1 ? 0 : 1) + '">' +
    (s.status == 1 ? '停用' : '启用') + '</a></td></tr>'
  ).join('') : emptyRow(7);
}

async function renderSupplies() {
  const kw = ($('#kwSup').value || '').trim();
  const q = [];
  if (kw) q.push('keyword=' + encodeURIComponent(kw));
  const st = SORT.supplies;
  if (st && st.key) { q.push('sort=' + st.key); q.push('dir=' + st.dir); }
  const rows = await API('/api/supplies' + (q.length ? '?' + q.join('&') : ''));
  const total = rows.__total;
  $('#cntPrice').textContent = (total != null && total > rows.length)
    ? rows.length + ' 条 / 共 ' + total + ' 条（已截断，请用搜索缩小）'
    : rows.length + ' 条';
  paintSort('supplies');
  $('#rowsPrice').innerHTML = rows.length ? rows.map(s =>
    '<tr><td><span class="code">' + esc(s.part_code) + '</span> ' + esc(s.part_name) + '</td>' +
    '<td>' + esc(s.supplier_name) + '</td>' +
    '<td class="r">' + money(s.supply_price) + '</td>' +
    '<td class="m">' + esc(String(s.effective_date).slice(0, 10)) + '</td>' +
    '<td class="r">' + s.lead_time_days + ' 天</td>' +
    '<td class="r">' + num(s.min_order_qty) + '</td>' +
    '<td class="act"><a data-act="delSupply" data-tab="supplies" data-id="' + s.part_id + '-' + s.supplier_id +
    '" data-supplier="' + s.supplier_id +
    '" data-part="' + s.part_id + '" data-eff="' + esc(String(s.effective_date).slice(0, 10)) + '">删除</a></td></tr>'
  ).join('') : emptyRow(7);
}

async function renderBom(o) {
  const rows = await API('/api/bom');
  $('#cntBom').textContent = rows.length;
  // 「展开缺件」下拉：列出所有已维护 BOM 的父件（成品）
  const parents = [];
  rows.forEach(b => {
    if (!parents.some(p => p.id === b.parent_part_id)) {
      parents.push({ id: b.parent_part_id, label: b.parent_code + ' ' + b.parent_name });
    }
  });
  const bp = $('#bomParent');
  if (bp) bp.innerHTML = '<option value="">选择成品</option>' +
    parents.map(p => '<option value="' + p.id + '">' + esc(p.label) + '</option>').join('');
  if (!rows.length) { $('#rowsBom').innerHTML = emptyRow(4); void o; return; }

  // 接口按 parent_part_id 排序返回，这里把同一父件的多行归成一组，
  // 父件单元格用 rowspan 合并 —— 一个成品挂几个子件，一眼就看得出来
  const groups = [];
  rows.forEach(b => {
    let g = groups[groups.length - 1];
    if (!g || g.pid !== b.parent_part_id) { g = { pid: b.parent_part_id, rows: [] }; groups.push(g); }
    g.rows.push(b);
  });

  $('#rowsBom').innerHTML = groups.map(g => g.rows.map((b, i) => {
    const head = i === 0
      ? '<td class="bomp" rowspan="' + g.rows.length + '"><span class="code">' + esc(b.parent_code) + '</span> ' +
        esc(b.parent_name) + '<div class="sub">' + g.rows.length + ' 个子件</div></td>'
      : '';
    return '<tr class="' + (i === 0 ? 'grp' : '') + '">' + head +
      '<td><span class="code">' + esc(b.comp_code) + '</span> ' + esc(b.comp_name) + '</td>' +
      '<td class="r">' + num(b.qty) + ' ' + esc(b.unit) + '</td>' +
      '<td class="act"><a data-act="delBom" data-tab="bom" data-id="' + b.id + '">删除</a></td></tr>';
  }).join('')).join('');
  void o;
}

/* （展开缺件）按「成品 × 数量」递归展开所有子件，对比启用仓现有库存算缺口 */
async function expandBom() {
  const pid = $('#bomParent') && $('#bomParent').value;
  const qty = ($('#bomQty') && $('#bomQty').value) || 1;
  const box = $('#bomExpandBox');
  if (!pid) return toast('先选择一个成品零件');
  try {
    const d = await API('/api/bom/expand?part_id=' + pid + '&qty=' + encodeURIComponent(qty));
    box.style.display = 'block';
    if (!d.rows.length) { box.innerHTML = '<div class="m">这个成品还没有维护 BOM 子件</div>'; return; }
    const head = '<div class="m" style="padding:4px 0 8px">' +
      esc(d.parent.part_code + ' ' + d.parent.part_name) + ' × ' + num(d.qty) + esc(d.parent.unit || '') +
      '：直接子件 <b>' + num(d.direct_count) + '</b> 种；递归展开 <b>' + d.rows.length + '</b> 种零件（含间接），' +
      (d.shortage.length ? '<b style="color:#ffb020">缺 ' + d.shortage.length + ' 种</b>' : '<b style="color:#7ddc8a">库存够</b>') +
      '。现有量只统计启用仓，停用仓库存不算可用</div>';
    box.innerHTML = head +
      '<table class="t tight"><thead><tr><th>子件</th><th class="r">单位用量</th>' +
      '<th class="r">需求</th><th class="r">启用仓可用</th><th class="r">缺口</th></tr></thead><tbody>' +
      d.rows.map(r => '<tr' + (r.gap > 0 ? ' class="low"' : '') + '>' +
        '<td><span class="code">' + esc(r.part_code) + '</span> ' + esc(r.part_name) + '</td>' +
        '<td class="r">' + num(r.unit_need) + '</td>' +
        '<td class="r">' + num(r.need_qty) + ' ' + esc(r.unit) + '</td>' +
        '<td class="r">' + num(r.stock_qty) + '</td>' +
        '<td class="r">' + (r.gap > 0 ? '<b style="color:#ffb020">' + num(r.gap) + '</b>' : '—') + '</td></tr>').join('') +
      '</tbody></table>';
  } catch (e) { toast(e.message); }
}

/* ---- 基础数据：写操作（增 / 改 / 停用 / 删） ---- */
document.addEventListener('click', async e => {
  const a = e.target.closest('#masterPanes [data-act]');
  if (!a) return;
  const tab = a.dataset.tab;
  const act = a.dataset.act;
  try {
    if (act === 'add') return masterForm(tab, null);
    if (act === 'edit') return masterForm(tab, a.dataset.id);

    if (act === 'toggle') {
      const meta = {
        parts: ['/api/parts', '/api/parts/'],
        warehouses: ['/api/warehouses', '/api/warehouses/'],
        suppliers: ['/api/suppliers', '/api/suppliers/'],
      }[tab];
      if (!meta) return;
      const list = await API(meta[0]);
      const cur = list.find(x => x.id == a.dataset.id);
      if (!cur) throw new Error('记录不存在，请刷新');
      await API(meta[1] + a.dataset.id, {
        method: 'PUT',
        body: Object.assign({}, cur, { status: Number(a.dataset.to) }),
      });
      toast(a.dataset.to == '0' ? '已停用' : '已启用');
      return loadMaster();
    }

    if (act === 'del') {
      if (!await askConfirm({ title: '删除类别', text: '确认删除该类别？', note: '删除后不可恢复；若类别下还有零件或子类别，系统会拒绝。', okText: '删除', danger: true })) return;
      await API('/api/categories/' + a.dataset.id, { method: 'DELETE' });
      toast('类别已删除');
      return loadMaster();
    }
    if (act === 'delSupply') {
      if (!await askConfirm({ title: '删除价格记录', text: '确认删除这条价格记录？', note: '只删这一条，其它供应商/其它日期的记录不受影响。', okText: '删除', danger: true })) return;
      await API('/api/supplies/' + a.dataset.supplier + '/' + a.dataset.part + '/' + a.dataset.eff, { method: 'DELETE' });
      toast('价格记录已删除');
      return loadMaster();
    }
    if (act === 'delBom') {
      if (!await askConfirm({ title: '删除 BOM 行', text: '确认删除这行 BOM？', note: '只删这一条组成关系，父件和子件零件本身不会删除。', okText: '删除', danger: true })) return;
      await API('/api/bom/' + a.dataset.id, { method: 'DELETE' });
      toast('BOM 已删除');
      return loadMaster();
    }
  } catch (err) { toast(err.message); }
});

/* ---- 表单（同一个弹窗按 tab 变形） ---- */
async function masterForm(tab, id) {
  const o = await loadOptions();
  const catOpts = [{ v: '', t: '（请选择）' }].concat(
    o.categories.map(c => ({ v: c.id, t: (c.level == 2 ? '　└ ' : '') + c.cat_name })));
  const lv1 = [{ v: '', t: '（无，一级类别）' }].concat(
    o.categories.filter(c => c.level == 1).map(c => ({ v: c.id, t: c.cat_name })));
  const partOpts = [{ v: '', t: '（请选择零件）' }].concat(
    o.parts.map(p => ({ v: p.id, t: p.part_code + ' ' + p.part_name })));
  const supOpts = [{ v: '', t: '（请选择供应商）' }].concat(
    o.suppliers.map(s => ({ v: s.id, t: s.supplier_name })));

  let url = '', title = '', body = '', payload = null;

  if (tab === 'parts') {
    title = id ? '编辑零件' : '新增零件';
    url = id ? '/api/parts/' + id : '/api/parts';
    let d = { part_code: '', part_name: '', category_id: '', spec: '', unit: '个', safety_stock: 0, unit_price: 0, status: 1 };
    if (id) d = (await API('/api/parts')).find(x => x.id == id) || d;
    body = '<div class="form-grid">' +
      field('零件编码 *', input('part_code', d.part_code)) +
      field('零件名称 *', input('part_name', d.part_name)) +
      field('类别 *', select('category_id', catOpts, d.category_id)) +
      field('规格型号', input('spec', d.spec)) +
      field('单位 *', input('unit', d.unit)) +
      field('安全库存', input('safety_stock', d.safety_stock, 'number', 'step="0.01"')) +
      field('参考单价', input('unit_price', d.unit_price, 'number', 'step="0.01"')) +
      field('状态', select('status', [{ v: 1, t: '启用' }, { v: 0, t: '停用' }], d.status)) +
      '</div>';
    payload = () => formVals($('#modalBody'));

  } else if (tab === 'warehouses') {
    title = id ? '编辑仓库' : '新增仓库';
    url = id ? '/api/warehouses/' + id : '/api/warehouses';
    let d = { wh_code: '', wh_name: '', address: '', status: 1, keeper_id: '', remark: '' };
    if (id) d = (await API('/api/warehouses')).find(x => x.id == id) || d;
    const keeperOpts = [{ v: '', t: '（不指定）' }].concat(
      (o.keepers || []).map(k => ({ v: k.id, t: k.real_name || ('用户 ' + k.id) })));
    body = '<div class="form-grid">' +
      field('仓库编码 *', input('wh_code', d.wh_code)) +
      field('仓库名称 *', input('wh_name', d.wh_name)) +
      field('负责库管员', select('keeper_id', keeperOpts, d.keeper_id || '')) +
      field('地址', input('address', d.address)) +
      field('状态', select('status', [{ v: 1, t: '启用' }, { v: 0, t: '停用' }], d.status)) +
      '</div>';
    payload = () => formVals($('#modalBody'));

  } else if (tab === 'categories') {
    title = id ? '编辑类别' : '新增类别';
    url = id ? '/api/categories/' + id : '/api/categories';
    let d = { cat_code: '', cat_name: '', level: 1, parent_id: '', sort_no: 0 };
    if (id) d = (await API('/api/categories')).find(x => x.id == id) || d;
    body = '<div class="form-grid">' +
      field('类别编码 *', input('cat_code', d.cat_code)) +
      field('类别名称 *', input('cat_name', d.cat_name)) +
      field('层级 *', select('level', [{ v: 1, t: '一级类别' }, { v: 2, t: '二级类别' }], d.level)) +
      field('上级类别（二级必选）', select('parent_id', lv1, d.parent_id)) +
      field('排序号', input('sort_no', d.sort_no, 'number')) +
      '</div>';
    payload = () => formVals($('#modalBody'));

  } else if (tab === 'suppliers') {
    title = id ? '编辑供应商' : '新增供应商';
    url = id ? '/api/suppliers/' + id : '/api/suppliers';
    let d = { supplier_code: '', supplier_name: '', contact_person: '', phone: '', email: '', credit_level: 3, address: '', status: 1 };
    if (id) d = (await API('/api/suppliers')).find(x => x.id == id) || d;
    body = '<div class="form-grid">' +
      field('供应商编码 *', input('supplier_code', d.supplier_code)) +
      field('供应商名称 *', input('supplier_name', d.supplier_name)) +
      field('联系人', input('contact_person', d.contact_person)) +
      field('电话', input('phone', d.phone)) +
      field('邮箱', input('email', d.email)) +
      field('信用评级(1-5)', input('credit_level', d.credit_level, 'number', 'min="1" max="5"')) +
      field('地址', input('address', d.address)) +
      field('状态', select('status', [{ v: 1, t: '启用' }, { v: 0, t: '停用' }], d.status)) +
      '</div>';
    payload = () => formVals($('#modalBody'));

  } else if (tab === 'supplies') {
    title = '新增供应价（新版本）';
    url = '/api/supplies';
    body = '<div class="form-grid">' +
      field('供应商 *', select('supplier_id', supOpts, '')) +
      field('零件 *', select('part_id', partOpts, '')) +
      field('生效日期 *', input('effective_date', todayStr(), 'date')) +
      field('供应价 *', input('supply_price', '', 'number', 'step="0.01"')) +
      field('供货周期(天)', input('lead_time_days', 0, 'number')) +
      field('最小起订量', input('min_order_qty', 0, 'number', 'step="0.01"')) +
      '</div>';
    payload = () => formVals($('#modalBody'));

  } else if (tab === 'bom') {
    title = '新增 BOM 行';
    url = '/api/bom';
    body = '<div class="form-grid">' +
      field('父件（成品）*', select('parent_part_id', partOpts, '')) +
      field('子件（组件）*', select('component_part_id', partOpts, '')) +
      field('单位用量 *', input('qty', 1, 'number', 'step="0.001"')) +
      '</div>';
    payload = () => formVals($('#modalBody'));
  }

  openModal(title, body, async () => {
    const v = payload();
    await API(url, { method: id ? 'PUT' : 'POST', body: v });
    toast(id ? '已保存' : '已新增');
    await loadMaster();
  });
}

/* ==========================================================================
   ③ 采购：订单 / 比价 / 到货入库
   ========================================================================== */
async function loadPurchase() {
  await loadOptions();
  const o = OPT;
  const data = await API('/api/purchases');
  const orders = data.orders || [];
  const pending = orders.filter(x => x.status === '已下单' || x.status === '部分到货').length;
  $('#poChip').textContent = pending + ' 张待到货';

  $('#poRows').innerHTML = orders.length ? orders.map(o2 => {
    const q = Number(o2.qty), r = Number(o2.received);
    return '<tr class="pick" data-id="' + o2.id + '"><td class="code">' + esc(o2.order_no) + '</td>' +
      '<td>' + esc(o2.supplier_name) + '</td><td class="r">' + money(o2.total_amount) + '</td>' +
      '<td class="r">' + num(r) + ' / ' + num(q) + '</td>' +
      '<td class="m">' + esc(String(o2.order_date).slice(0, 10)) + '</td><td>' + badge(o2.status) + '</td></tr>';
  }).join('') : emptyRow(6, '还没有采购单，点右上「新建采购单」');

  const poSel = [{ v: '', t: '（选择采购单查看明细）' }].concat(
    orders.filter(x => x.status !== '已取消' && x.status !== '已拒收').map(x => ({ v: x.id, t: x.order_no + ' · ' + x.supplier_name + ' · ' + x.status })));
  $('#rcvOrder').innerHTML = poSel.map(x => '<option value="' + x.v + '">' + esc(x.t) + '</option>').join('');

  const partsWithSupply = await API('/api/supplies');
  const uniq = [];
  partsWithSupply.forEach(r => { if (!uniq.find(x => x.part_id === r.part_id)) uniq.push({ id: r.part_id, t: r.part_code + ' ' + r.part_name }); });
  CMP_ITEMS = uniq;
  CMP_CUR = null;
  $('#cmpKw').value = '';
  $('#cmpKw').disabled = !uniq.length;
  $('#cmpKw').placeholder = uniq.length ? '输入编码 / 名称筛选零件' : '（还没有供应价数据）';
  if (uniq.length) {
    cmpPick(uniq[0]);                       // 默认还是选第一个，和以前行为一致
  } else {
    $('#cmpOpts').hidden = true;
    cmpSetTop(false);
    $('#cmpList').innerHTML = '<li class="empty">先在「基础数据 → 供应价」里录入价格</li>';
  }
}

/* ---- 比价的零件选择器：可输入过滤的下拉，零件几百个也能直接打编码定位 ---- */
let CMP_ITEMS = [], CMP_CUR = null;

function cmpRenderOpts(kw) {
  const k = (kw || '').trim().toLowerCase();
  const hit = CMP_ITEMS.filter(x => !k || x.t.toLowerCase().indexOf(k) !== -1).slice(0, 60);
  $('#cmpOpts').innerHTML = hit.length
    ? hit.map(x => '<li data-id="' + x.id + '"' + (x.id === CMP_CUR ? ' class="on"' : '') + '>' + esc(x.t) + '</li>').join('')
    : '<li class="empty">没有匹配的零件</li>';
  const more = CMP_ITEMS.filter(x => !k || x.t.toLowerCase().indexOf(k) !== -1).length - hit.length;
  if (more > 0) $('#cmpOpts').innerHTML += '<li class="empty">还有 ' + more + ' 条，继续输入缩小范围</li>';
}

function cmpPick(item) {
  if (!item) return;
  CMP_CUR = item.id;
  $('#cmpKw').value = item.t;
  $('#cmpOpts').hidden = true;
  cmpSetTop(false);
  loadCompare(item.id);
}

/* 卡片自身的 transform 会形成层叠上下文，单靠下拉的 z-index 顶不出去；
   展开时把整张卡片抬到前面，收起时还原 */
function cmpSetTop(on) {
  const card = $('#cmpCombo') && $('#cmpCombo').closest('.card');
  if (card) card.classList.toggle('cmp-on', on);
}

document.addEventListener('input', e => {
  if (e.target.id !== 'cmpKw') return;
  $('#cmpOpts').hidden = false;
  cmpSetTop(true);
  cmpRenderOpts(e.target.value);
});

document.addEventListener('focusin', e => {
  if (e.target.id !== 'cmpKw' || $('#cmpKw').disabled) return;
  const cur = CMP_ITEMS.find(x => x.id === CMP_CUR);
  const same = cur && e.target.value === cur.t;
  $('#cmpOpts').hidden = false;
  cmpSetTop(true);
  cmpRenderOpts(same ? '' : e.target.value);   // 已选中状态点进来，先展示全部
});

// mousedown + preventDefault：避免 input 先失焦、列表被收起导致点不中
document.addEventListener('mousedown', e => {
  const li = e.target.closest('#cmpOpts li[data-id]');
  if (!li) return;
  e.preventDefault();
  cmpPick(CMP_ITEMS.find(x => String(x.id) === li.dataset.id));
});

document.addEventListener('click', e => {
  if (e.target.closest('#cmpCombo')) return;
  const ul = $('#cmpOpts');
  if (ul) { ul.hidden = true; cmpSetTop(false); }
});

async function loadCompare(partId) {
  const d = await API('/api/supplies/compare?part_id=' + partId);
  const rows = d.rows || [];
  $('#cmpList').innerHTML = rows.length ? rows.map((r, i) =>
    '<li class="' + (i === 0 ? 'best' : '') + '"><span class="sup"><b>' + esc(r.supplier_name) + '</b>' +
    '<span>供货周期 ' + r.lead_time_days + ' 天 · 起订 ' + num(r.min_order_qty) + '</span></span>' +
    (i === 0 ? '<span class="badge">最低报价</span>' : '') +
    '<span class="price">' + money(r.supply_price) + '</span></li>'
  ).join('') : '<li class="empty">这个零件还没有供应价</li>';
}

async function loadReceive(oid) {
  if (!oid) { $('#rcvItems').innerHTML = emptyRow(6, '先在上方选择一张采购单'); return; }
  const d = await API('/api/purchases/' + oid);
  const wh = OPT.warehouses.map(w => ({ v: w.id, t: w.wh_name }));
  $('#rcvItems').innerHTML = d.items.map(it => {
    const left = Number(it.quantity) - Number(it.received_qty);
    return '<tr data-part="' + it.part_id + '"><td class="code">' + esc(it.part_code) + '</td>' +
      '<td>' + esc(it.part_name) + '</td><td class="m">' + esc(it.unit) + '</td>' +
      '<td class="r">' + num(it.quantity) + '</td>' +
      '<td class="r">' + num(it.received_qty) + '</td>' +
      '<td class="r">' + (left > 0
        ? '<input class="q rcv-qty" type="number" min="0" max="' + left + '" value="' + left + '" style="width:96px;text-align:right">'
        : '<span class="m">已收完</span>') + '</td>' +
      '<td>' + (left > 0 ? '<select class="q rcv-wh" style="width:110px">' +
        wh.map(w => '<option value="' + w.v + '">' + esc(w.t) + '</option>').join('') + '</select>' : '<span class="m">—</span>') + '</td></tr>';
  }).join('') || emptyRow(7);
}

document.addEventListener('click', async e => {
  if (e.target.closest('#cmpGo')) { const p = $('#cmpPart').value; if (p) { try { await loadCompare(p); } catch (err) { toast(err.message); } } return; }
  const pick = e.target.closest('#poRows tr.pick');
  if (pick) { $$('#poRows tr.pick').forEach(t => t.classList.toggle('on', t === pick)); $('#rcvOrder').value = pick.dataset.id; try { await loadReceive(pick.dataset.id); } catch (err) { toast(err.message); } return; }
});

/* ==========================================================================
   ④ 领用：申请 / 明细 / 审核发料
   ========================================================================== */
let CUR_REQ = null;

async function loadRequisition() {
  await loadOptions();
  const d = await API('/api/requisitions');
  const rows = d.rows || [];
  $('#reqChip').textContent = rows.filter(r => r.status === '待审核').length + ' 张待审核';
  $('#reqRows').innerHTML = rows.length ? rows.map(r =>
    '<tr class="pick" data-id="' + r.id + '"><td class="code">' + esc(r.req_no) + '</td>' +
    '<td class="m">' + esc([r.work_order_no, r.equipment_no].filter(Boolean).join(' / ') || '—') + '</td>' +
    '<td>' + esc(r.requester) + '</td><td class="r">' + money(r.total_amount) + '</td>' +
    '<td class="m">' + esc(r.apply_time) + '</td><td>' + badge(r.status) + '</td></tr>'
  ).join('') : emptyRow(6, '还没有领用单');
  // 优先选中第一张「待审核」，方便直接审核/驳回；没有则选最新一张
  const first = rows.find(r => r.status === '待审核') || rows[0];
  if (first) await loadReqDetail(first.id);
  else $('#reqDetail').innerHTML = '<div class="empty" style="padding:26px 0;text-align:center">暂无单据</div>';
}

async function loadReqDetail(rid) {
  CUR_REQ = rid;
  $$('#reqRows tr.pick').forEach(t => t.classList.toggle('on', String(t.dataset.id) === String(rid)));
  const d = await API('/api/requisitions/' + rid);
  const h = d.head, items = d.items || [];
  const logs = d.logs || [];
  const canSeeLogs = S.user.role_code === 'requester' || hasPerm('stock_log.read');
  const showLogOperator = hasPerm('stock_log.read');
  const canApprove = hasPerm('requisition.approve') && h.status === '待审核';
  const canReverse = hasPerm('requisition.approve') && h.status === '已发料';
  $('#reqDetail').innerHTML =
    '<div class="dh"><b>' + esc(h.req_no) + '</b>' + badge(h.status) + '</div>' +
    '<div class="dm">发料仓 ' + esc(h.wh_name) + ' · 申请人 ' + esc(h.requester) +
    ' · 工单 ' + esc(h.work_order_no || '—') + ' · 设备 ' + esc(h.equipment_no || '—') +
    ' · 合计 ' + money(h.total_amount) + '</div>' +
    '<div class="in"><table class="t"><thead><tr><th>零件</th><th class="r">数量</th><th>单位</th><th class="r">单价</th><th class="r">金额</th></tr></thead><tbody>' +
    (items.length ? items.map(it => '<tr><td><span class="code">' + esc(it.part_code) + '</span> ' + esc(it.part_name) + '</td>' +
      '<td class="r">' + num(it.quantity) + '</td><td class="m">' + esc(it.unit) + '</td>' +
      '<td class="r">' + money(it.unit_price) + '</td>' +
      '<td class="r">' + money(it.amount) + '</td></tr>').join('') : emptyRow(5)) +
    '</tbody></table>' +
    (canSeeLogs ? '<h4 style="margin:14px 0 6px">本单库存流水 <small>只读</small></h4>' +
      '<div class="in"><table class="t tight"><thead><tr><th>时间</th><th>零件</th><th>类型</th><th class="r">变动</th>' +
      (showLogOperator ? '<th>操作人</th>' : '') + '</tr></thead><tbody>' +
      (logs.length ? logs.map(l => '<tr><td class="m">' + esc(l.t) + '</td>' +
        '<td><span class="code">' + esc(l.part_code) + '</span> ' + esc(l.part_name) + '</td>' +
        '<td>' + esc(l.change_type) + '</td><td class="r">' + num(l.change_qty) + '</td>' +
        (showLogOperator ? '<td class="m">' + esc(l.operator) + '</td>' : '') + '</tr>').join('')
        : emptyRow(showLogOperator ? 5 : 4, '本单还没有库存流水')) +
      '</tbody></table></div>' : '') +
    '<div class="dact">' +
    (canApprove ? '<button class="btn pri" id="reqApprove">审核通过 · 发料</button><button class="btn" id="reqReject">驳回</button>' : '') +
    (canReverse ? '<button class="btn" id="reqReverse">冲销退回</button>' : '') +
    '<span class="note">发料后库存立即扣减并留流水；单据不可再改，需要退回请用「冲销退回」</span>' +
    '</div></div>';

  const ap = $('#reqApprove'), rj = $('#reqReject');
  if (ap) ap.onclick = async () => {
    if (!await askConfirm({ title: '审核发料', text: '确认审核通过并发料？', note: '库存会立即扣减，并写入一条「领用出库」流水；发料后单据不可再改。', okText: '确认发料', danger: true })) return;
    try { await API('/api/requisitions/' + rid + '/approve', { method: 'POST' }); toast('已发料，库存已扣减'); await loadRequisition(); }
    catch (err) { toast(err.message); }
  };
  if (rj) rj.onclick = async () => {
    if (!await askConfirm({ title: '驳回领用单', text: '确认驳回这张领用单？', note: '单据会变为「已驳回」（不记账的作废），库存不发生变化。', okText: '驳回', danger: true })) return;
    try { await API('/api/requisitions/' + rid + '/reject', { method: 'POST' }); toast('已驳回'); await loadRequisition(); }
    catch (err) { toast(err.message); }
  };
  const rv = $('#reqReverse');
  if (rv) rv.onclick = async () => {
    if (!await askConfirm({ title: '冲销退回', text: '确认整单冲销退回？', note: '库存会按明细数量整单加回，并写一条「领用退回」流水；单据变为「已冲销」，只能冲一次。', okText: '确认冲销', danger: true })) return;
    try { await API('/api/requisitions/' + rid + '/reverse', { method: 'POST' }); toast('已冲销，库存已加回'); await loadRequisition(); }
    catch (err) { toast(err.message); }
  };
}

/* ==========================================================================
   ⑤ 库存：多仓分布 / 预警 / 盘点
   ========================================================================== */
let STK_ONLY = false;   // 库存表是否只看"低于安全线"

async function loadStock() {
  await loadOptions();
  let alerts = [];
  try {
    alerts = await API('/api/stock/alerts');
    $('#stkChip').textContent = alerts.length + ' 项低于安全线';
  } catch (e) { /* 忽略徽章失败 */ }
  STK_ONLY = false;
  renderStockAlert(alerts);

  $('#stkWh').innerHTML = '<option value="">全部仓库</option>' +
    OPT.warehouses.map(w => '<option value="' + w.id + '">' + esc(w.wh_name) + '</option>').join('');
  await loadStockRows();
}

/* 预警横幅：不是只报第一条，而是"总数 + 最严重前 3 条 + 一键只看不足"。
   多条不足时先看最缺的，再点按钮把表格过滤成预警清单。 */
function renderStockAlert(alerts) {
  const box = $('#stkAlert');
  if (!box) return;
  const show = alerts.length > 0;
  box.style.display = show ? 'block' : 'none';
  if (!show) return;
  $('#stkAlertTitle').textContent = '共 ' + alerts.length + ' 项低于安全线';
  $('#stkAlertList').innerHTML = alerts.slice(0, 3).map(a =>
    '<li><span class="code">' + esc(a.part_code) + '</span> ' + esc(a.part_name) +
    '（' + esc(a.wh_name) + '）缺 <b style="color:#ffb020">' + num(a.gap) + '</b> ' + esc(a.unit) +
    '（现 ' + num(a.quantity) + ' / 安全线 ' + num(a.safety_stock) + '）</li>'
  ).join('') + (alerts.length > 3
    ? '<li class="m">…还有 ' + (alerts.length - 3) + ' 项，点「只看不足」在表里看全</li>' : '');
  syncStockOnlyBtn();
}

function syncStockOnlyBtn() {
  const b = $('#stkAlertOnly');
  if (!b) return;
  b.textContent = STK_ONLY ? '显示全部' : '只看不足';
  b.classList.toggle('pri', STK_ONLY);
}

/* 慢动预警：超过 90 天没有动碰（或从未动碰）且还有库存的零件，按占用金额排序 */
async function loadStockSlow() {
  try {
    const d = await API('/api/stock/alerts?type=slow&days=90');
    const box = $('#stkAlert');
    if (!box) return;
    box.style.display = 'block';
    if (!d.length) {
      $('#stkAlertTitle').textContent = '没有超过 90 天没动碰的库存';
      $('#stkAlertList').innerHTML = '';
      return;
    }
    $('#stkAlertTitle').textContent = '共 ' + d.length + ' 项超过 90 天没有动碰';
    $('#stkAlertList').innerHTML = d.slice(0, 3).map(a =>
      '<li><span class="code">' + esc(a.part_code) + '</span> ' + esc(a.part_name) +
      '（' + esc(a.wh_name) + '）' +
      (a.no_move_days == null ? '从未动碰' : '已 ' + num(a.no_move_days) + ' 天') +
      '，占用 <b style="color:#ffb020">' + money(a.stock_amount) + '</b></li>'
    ).join('') + (d.length > 3 ? '<li class="m">…还有 ' + (d.length - 3) + ' 项</li>' : '');
  } catch (e) { toast(e.message); }
}

async function loadStockRows() {
  const kw = ($('#stkKw').value || '').trim();
  const wh = $('#stkWh').value;
  const q = [];
  if (kw) q.push('keyword=' + encodeURIComponent(kw));
  if (wh) q.push('warehouse_id=' + wh);
  if (STK_ONLY) q.push('below_safety=1');
  const st = SORT.stock;
  if (st && st.key) { q.push('sort=' + st.key); q.push('dir=' + st.dir); }
  const d = await API('/api/stock' + (q.length ? '?' + q.join('&') : ''));
  const rows = d.rows || [];
  const total = d.__total;
  paintSort('stock');
  $('#stkRows').innerHTML = rows.length ? rows.map(r =>
    '<tr' + (r.below_safety == 1 ? ' class="low"' : '') + '><td class="code">' + esc(r.part_code) + '</td>' +
    '<td>' + esc(r.part_name) + '</td>' +
    '<td class="m">' + esc(r.wh_name) + '</td><td class="m">' + esc(r.cat_name) + '</td>' +
    '<td class="r"><b>' + num(r.quantity) + '</b> ' + esc(r.unit) + '</td>' +
    '<td class="r">' + num(r.safety_stock) + '</td>' +
    '<td>' + (r.below_safety == 1 ? '<span class="st wait">不足</span>' : '<span class="st ok">充足</span>') + '</td></tr>'
  ).join('') : emptyRow(7, STK_ONLY ? '没有低于安全线的零件' : '没有匹配的库存');
  $('#stkCount').textContent = (total != null && total > rows.length)
    ? rows.length + ' 条 / 共 ' + total + ' 条（已截断，请用搜索缩小）'
    : rows.length + ' 条';
  syncStockOnlyBtn();
}

/* ==========================================================================
   ⑥ 报表
   ========================================================================== */
async function loadReport() {
  await loadOptions();
  await loadReportValue();
  const ym = $('#repYm').value || '';
  await loadReportCons(ym);
}

async function loadReportValue() {
  const d = await API('/api/reports/stock-value');
  const rows = d.rows || [];
  const mx = Number(d.max) || 1;
  $('#repValue').innerHTML = rows.length ? rows.map(r =>
    '<li><div class="lbl"><span>' + esc(r.cat_name) + '</span><span>' + money(r.amount) + '</span></div>' +
    '<div class="track"><div class="fill" style="width:' + Math.max(3, Number(r.amount) / mx * 100) + '%"></div></div></li>'
  ).join('') : '<li class="empty">还没有库存数据</li>';
  $('#repValueTotal').textContent = money(d.total);
  const meta = $('#repValueMeta');
  if (meta) {
    meta.innerHTML = '呆滞（90 天未动碰）' + money(d.slow_amount) +
      ' · 占比 ' + (Number(d.slow_ratio || 0) * 100).toFixed(1) + '%' +
      '　|　近 12 个月消耗 ' + money(d.year_consumption) +
      ' · 年周转率 ' + (d.turnover || 0) + ' 次';
  }
}

async function loadReportCons(ym) {
  const d = await API('/api/reports/consumption' + (ym ? '?ym=' + encodeURIComponent(ym) : ''));
  if (!$('#repYm').value) $('#repYm').value = d.ym;
  const rows = d.rows || [];
  $('#repCons').innerHTML = rows.length ? rows.map(r =>
    '<tr><td class="code">' + esc(r.part_code) + '</td><td>' + esc(r.part_name) + '</td>' +
    '<td class="r">' + num(r.qty) + '</td><td class="m">' + esc(r.unit) + '</td>' +
    '<td class="r">' + money(r.amount) + '</td></tr>'
  ).join('') : emptyRow(5, d.ym + ' 还没有已发料的领用');
  $('#repConsTotal').textContent = money(d.total);
  $('#repConsYm').textContent = d.ym;
}

/* ==========================================================================
   ⑦ AI 助手（选做 · 预留）：按需求整页改成"开发中"占位，所有角色一致
   - /api/ai/overview 接口保留不动（表结构与只读边界仍在），将来真接入时再改这里
   ========================================================================== */
const AI_WIP_TEXT = '（正在开发中......）';

async function loadAI() {
  const chip = $('#aiChip');
  if (chip) chip.textContent = '开发中';
  const box = $('#aiWipText');
  if (!box) return;
  // 逐字拆 span，CSS 用 nth-child(odd/even) 做橙白交替 + 上下交错
  box.innerHTML = AI_WIP_TEXT.split('').map(ch => '<span>' + esc(ch) + '</span>').join('');
}

/* ==========================================================================
   面板入口（app.js 的 openPanel 会调用 loadPanel）
   ========================================================================== */
const LOADERS = {
  dashboard: loadDashboard,
  master: loadMaster,
  purchase: loadPurchase,
  requisition: loadRequisition,
  stock: loadStock,
  report: loadReport,
  ai: loadAI,
};

async function loadPanel(key) {
  const fn = LOADERS[key];
  if (!fn) return;
  try {
    await fn();
  } catch (e) {
    console.error('[loadPanel]', key, e);
    toast(e.message || '数据加载失败');
  }
}
window.loadPanel = loadPanel;

/* ---------------- 全局一次性绑定 ---------------- */
document.addEventListener('DOMContentLoaded', () => {
  // 弹窗按钮
  $('#modalX').onclick = closeModal;
  $('#modalCancel').onclick = closeModal;
  $('#modalScrim').onclick = e => { if (e.target === $('#modalScrim')) closeModal(); };
  $('#modalOk').onclick = async () => {
    if (!modalCtx) return;
    const btn = $('#modalOk'); btn.disabled = true;
    $('#modalErr').textContent = '';
    try { await modalCtx.onOk(); closeModal('ok'); }
    catch (e) { $('#modalErr').textContent = e.message || '保存失败'; }
    finally { btn.disabled = false; }
  };

  // 总览刷新
  const dr = $('#dashRefresh'); if (dr) dr.onclick = () => loadPanel('dashboard');

  // 基础数据：6 档切换由 CSS 完成，这里只负责「零件筛选」的取数刷新
  const kwParts = $('#kwParts');
  if (kwParts) kwParts.addEventListener('keydown', e => {
    if (e.key === 'Enter') renderParts(OPT).catch(err => toast(err.message));
  });
  const catParts = $('#catParts');
  if (catParts) catParts.onchange = () => renderParts(OPT).catch(err => toast(err.message));

  const kwSup = $('#kwSup');
  if (kwSup) kwSup.addEventListener('keydown', e => {
    if (e.key === 'Enter') renderSupplies().catch(err => toast(err.message));
  });

  // 采购
  const cmp = $('#cmpPart'); if (cmp) cmp.onchange = () => loadCompare(cmp.value);
  const rcv = $('#rcvOrder'); if (rcv) rcv.onchange = () => loadReceive(rcv.value);
  const poNew = $('#poNew'); if (poNew) poNew.onclick = newPurchaseForm;
  const rcvDo = $('#rcvDo'); if (rcvDo) rcvDo.onclick = doReceive;
  const poCancel = $('#poCancel'); if (poCancel) poCancel.onclick = cancelPurchase;
  const poReject = $('#poReject'); if (poReject) poReject.onclick = rejectPurchase;

  // 领用
  const reqNew = $('#reqNew'); if (reqNew) reqNew.onclick = newRequisitionForm;
  const reqRows = $('#reqRows');
  if (reqRows) reqRows.addEventListener('click', e => {
    const tr = e.target.closest('tr.pick');
    if (tr) loadReqDetail(tr.dataset.id).catch(err => toast(err.message));
  });

  // 库存
  const kw = $('#stkKw');
  if (kw) kw.addEventListener('keydown', e => { if (e.key === 'Enter') loadStockRows().catch(err => toast(err.message)); });
  const stkBtn = $('#stkQuery'); if (stkBtn) stkBtn.onclick = () => loadStockRows().catch(err => toast(err.message));
  const stkOnly = $('#stkAlertOnly'); if (stkOnly) stkOnly.onclick = () => {
    STK_ONLY = !STK_ONLY; syncStockOnlyBtn();
    loadStockRows().catch(err => toast(err.message));
  };
  const stkWh = $('#stkWh'); if (stkWh) stkWh.onchange = () => loadStockRows().catch(err => toast(err.message));
  const stkSlow = $('#stkSlow'); if (stkSlow) stkSlow.onclick = () => loadStockSlow();
  const chk = $('#stkCheck'); if (chk) chk.onclick = stockCheckForm;

  // 基础数据：BOM 展开缺件
  const bomExp = $('#bomExpand'); if (bomExp) bomExp.onclick = () => expandBom();

  // 报表
  const repYm = $('#repYm'); if (repYm) repYm.onchange = () => loadReportCons(repYm.value).catch(err => toast(err.message));
  const repGo = $('#repGo'); if (repGo) repGo.onclick = () => loadReportCons($('#repYm').value).catch(err => toast(err.message));

  // 主数据动态行渲染后也按能力清单隐藏无权限操作；不是只隐藏顶部新增按钮。
  const mp = $('#masterPanes');
  if (mp) {
    new MutationObserver(applyMasterPerms).observe(mp, { childList: true, subtree: true });
  }
  applyMasterPerms();
});

/* ---------------- 采购表单 ---------------- */
let PO_QUOTES = {};   // 当前采购单所选供应商的「零件 → 最新报价」映射

function itemRowsHtml(mode, parts) {
  const opts = parts.map(p => '<option value="' + p.id + '" data-price="' + p.unit_price + '">' +
    esc(p.part_code + ' ' + p.part_name) + '</option>').join('');
  return '<table class="t tight"><thead><tr><th style="width:46%">零件</th><th class="r">数量</th>' +
    (mode === 'purchase' ? '<th class="r">单价</th>' : '<th class="r">参考单价</th>') +
    '<th style="width:44px"></th></tr></thead><tbody id="itemBody"></tbody></table>' +
    '<div style="padding:6px 2px"><button type="button" class="btn" id="itemAdd">＋ 加一行</button></div>';
}
function addItemRow(mode, parts, preset) {
  const tr = document.createElement('tr');
  const opts = parts.map(p => '<option value="' + p.id + '" data-price="' + p.unit_price + '"' +
    (preset && preset.part_id == p.id ? ' selected' : '') + '>' + esc(p.part_code + ' ' + p.part_name) + '</option>').join('');
  tr.innerHTML = '<td><select class="q it-part">' + opts + '</select></td>' +
    '<td class="r"><input class="q it-qty" type="number" min="0" step="0.01" value="' +
    (preset ? preset.quantity : 1) + '" style="width:88px;text-align:right"></td>' +
    '<td class="r"><input class="q it-price" type="number" min="0" step="0.01" value="' +
    (preset ? (preset.unit_price || '') : '') + '" style="width:96px;text-align:right"' +
    (mode === 'requisition' ? ' readonly' : '') + '></td>' +
    '<td class="r"><a class="del-row">删</a></td>';
  const sel = tr.querySelector('.it-part');
  const price = tr.querySelector('.it-price');
  const sync = () => {
    if (mode === 'requisition') {
      const p = parts.find(x => x.id == sel.value);
      if (p) price.value = Number(p.unit_price).toFixed(2);
    } else if (mode === 'purchase') {
      if (PO_QUOTES[sel.value] != null) price.value = Number(PO_QUOTES[sel.value]).toFixed(2);
      else { price.value = ''; price.placeholder = '未报价'; }
    }
  };
  sel.onchange = sync; sync();
  tr.querySelector('.del-row').onclick = () => tr.remove();
  $('#itemBody').appendChild(tr);
}
function collectItems(mode) {
  return $$('#itemBody tr').map(tr => {
    const item = { part_id: tr.querySelector('.it-part').value, quantity: tr.querySelector('.it-qty').value };
    if (mode === 'purchase') item.unit_price = tr.querySelector('.it-price').value;
    return item;
  }).filter(x => x.part_id && Number(x.quantity) > 0);
}

async function newPurchaseForm() {
  const o = await loadOptions();
  const sup = o.suppliers.map(s => '<option value="' + s.id + '">' + esc(s.supplier_name) + '（' + s.credit_level + ' 级）</option>').join('');
  openModal('新建采购单',
    '<div class="form-grid">' +
    field('供应商 *', '<select class="q" name="supplier_id">' + sup + '</select>') +
    field('预计到货日期', input('expected_date', '', 'date')) +
    field('备注', input('remark', '')) +
    '</div><div class="form-label">采购明细</div>' +
    itemRowsHtml('purchase', o.parts), async () => {
      const v = formVals($('#modalBody'));
      const items = collectItems('purchase');
      if (!items.length) throw new Error('请至少填一条有效明细（零件 + 数量）');
      const r = await API('/api/purchases', { method: 'POST', body: { supplier_id: v.supplier_id, expected_date: v.expected_date, remark: v.remark, items } });
      if (r.no_quote && r.no_quote.length) {
        toast('采购单已创建 ' + r.order_no + '，注意：' + r.no_quote.map(x => x.part_name).join('、') + ' 该供应商未报价');
      } else {
        toast('采购单已创建：' + r.order_no);
      }
      await loadPanel('purchase');
    }, '创建');
  addItemRow('purchase', o.parts);
  $('#itemAdd').onclick = () => addItemRow('purchase', o.parts);
  // 选供应商后自动带出该供应商对各零件的最新报价（没报价的留空并提示）
  const supSel = $('#modalBody select[name="supplier_id"]');
  const fillQuotes = async () => {
    if (!supSel || !supSel.value) return;
    try {
      const qs = await API('/api/supplies/quotes?supplier_id=' + supSel.value);
      PO_QUOTES = {};
      qs.forEach(q => { PO_QUOTES[q.part_id] = q.supply_price; });
      $$('#itemBody tr').forEach(tr => {
        const sel = tr.querySelector('.it-part'), pr = tr.querySelector('.it-price');
        if (!sel || !pr) return;
        if (PO_QUOTES[sel.value] != null) pr.value = Number(PO_QUOTES[sel.value]).toFixed(2);
        else { pr.value = ''; pr.placeholder = '未报价'; }
      });
    } catch (e) { /* 取价失败不阻塞下单 */ }
  };
  if (supSel) { supSel.onchange = fillQuotes; fillQuotes(); }
}

async function doReceive() {
  const oid = $('#rcvOrder').value;
  if (!oid) return toast('先选择一张采购单');
  const rows = $$('#rcvItems tr[data-part]');
  const plans = rows.map(tr => {
    const q = tr.querySelector('.rcv-qty');
    if (!q) return null;
    return { part_id: tr.dataset.part, qty: q.value, wh: (tr.querySelector('.rcv-wh') || {}).value };
  }).filter(x => x && Number(x.qty) > 0);
  if (!plans.length) return toast('没有可入库的数量');
  if (!await askConfirm({ title: '确认入库', text: '按实收数量入库？', note: '会在同一事务内更新库存，并写入一条「入库」流水。', okText: '确认入库' })) return;
  let okCount = 0, errs = [];
  for (const p of plans) {
    try {
      await API('/api/purchases/' + oid + '/receive', { method: 'POST', body: { part_id: p.part_id, warehouse_id: p.wh, qty: p.qty } });
      okCount++;
    } catch (e) { errs.push(e.message); }
  }
  if (okCount) toast('已入库 ' + okCount + ' 行，库存与流水已更新');
  if (errs.length) toast('部分失败：' + errs.join('；'));
  await loadPanel('purchase');
}

async function cancelPurchase() {
  const oid = $('#rcvOrder').value;
  if (!oid) return toast('先选择一张采购单');
  if (!await askConfirm({ title: '取消采购单', text: '确认取消这张采购单？', note: '只有「草稿 / 已下单」且尚未到货的单据可以取消。', okText: '取消该单', danger: true })) return;
  try { await API('/api/purchases/' + oid + '/cancel', { method: 'POST' }); toast('已取消'); await loadPanel('purchase'); }
  catch (e) { toast(e.message); }
}

async function rejectPurchase() {
  const oid = $('#rcvOrder').value;
  if (!oid) return toast('先选择一张采购单');
  openModal('整单拒收',
    '<div class="form-grid">' + field('拒收原因', input('reject_reason', '', 'text', 'placeholder="如：抽检整批不合格"')) + '</div>' +
    '<div class="hint-line">整单拒收要求这张单「一行都没收过」。拒收只改单据状态，不写库存、不写流水（货没进库，账面就没发生），之后重新开一张单采购。</div>',
    async () => {
      const v = formVals($('#modalBody'));
      await API('/api/purchases/' + oid + '/reject', { method: 'POST', body: { reject_reason: v.reject_reason } });
      toast('已整单拒收，库存与流水未变动');
      await loadPanel('purchase');
    }, '确认拒收');
}

/* ---------------- 领用表单 ---------------- */
async function newRequisitionForm() {
  const o = await loadOptions();
  const wh = o.warehouses.map(w => '<option value="' + w.id + '">' + esc(w.wh_name) + '</option>').join('');
  const myWh = (S.user && S.user.warehouse_id) || '';
  openModal('新建领用单',
    '<div class="form-grid">' +
    field('发料仓库 *', '<select class="q" name="warehouse_id">' + wh + '</select>') +
    field('工单号', input('work_order_no', '')) +
    field('设备编号', input('equipment_no', '')) +
    field('备注', input('remark', '')) +
    '</div><div class="form-label">领用明细</div>' +
    itemRowsHtml('requisition', o.parts), async () => {
      const v = formVals($('#modalBody'));
      const items = collectItems('requisition');
      if (!items.length) throw new Error('请至少填一条有效明细（零件 + 数量）');
      const r = await API('/api/requisitions', { method: 'POST', body: { warehouse_id: v.warehouse_id, work_order_no: v.work_order_no, equipment_no: v.equipment_no, remark: v.remark, items } });
      if (r.shortage && r.shortage.length) {
        toast('已提交 ' + r.req_no + '，但缺件：' +
          r.shortage.map(s => s.part_name + ' 缺 ' + s.gap).join('、'));
      } else {
        toast('领用单已提交：' + r.req_no);
      }
      await loadPanel('requisition');
    }, '提交');
  if (myWh) $('#modalBody select[name="warehouse_id"]').value = myWh;
  addItemRow('requisition', o.parts);
  $('#itemAdd').onclick = () => addItemRow('requisition', o.parts);
}

/* ---------------- 盘点表单 ---------------- */
async function stockCheckForm() {
  const o = await loadOptions();
  const wh = o.warehouses.map(w => '<option value="' + w.id + '">' + esc(w.wh_name) + '</option>').join('');
  const pt = o.parts.map(p => '<option value="' + p.id + '">' + esc(p.part_code + ' ' + p.part_name) + '</option>').join('');
  openModal('库存盘点（把账面改成实盘）',
    '<div class="form-grid">' +
    field('仓库 *', '<select class="q" name="warehouse_id">' + wh + '</select>') +
    field('零件 *', '<select class="q" name="part_id">' + pt + '</select>') +
    field('实盘数量 *', input('new_qty', 0, 'number', 'step="0.01" min="0"')) +
    '</div><div class="hint-line">提交后账面数量改为实盘数，差额会写入一条「盘点调整」流水；差异为正为负都留痕。</div>',
    async () => {
      const v = formVals($('#modalBody'));
      await API('/api/stock/check', { method: 'POST', body: v });
      toast('盘点已调整，差异已写流水');
      await loadPanel('stock');
    }, '提交盘点');
}
