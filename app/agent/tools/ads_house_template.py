# app/agent/tools/ads_house_template.py
# Template HTML dashboard chi phí Ads của NYNA House (UCAV, MupiLand), theo bản thiết kế "Dashboard chi phí Ads NYNA
# House" (24/12/2026): 3 trang Hằng ngày / Theo tuần / Tổng quan tháng, lọc theo kênh.
# Dữ liệu (ads_house.build_house_payload) nhúng bằng embed_json; JS chỉ đọc JSON, mọi chữ đưa vào HTML qua esc().
# Không gọi server. Công thức và cách chấm giống ads_house.py: đổi một bên phải đổi bên kia.

from app.agent.tools.dashboard_template import embed_json

TEMPLATE = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<title>Dashboard chi phí Ads NYNA House</title>
<style>
:root{--red:#9E1B1B;--ink:#1F2430;--grey:#5B6270;--line:#E6E1E0;--soft:#FBF7F6}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font-family:Inter,"Segoe UI",Roboto,Arial,sans-serif}
p,h1,h2{margin:0}
.wrap{max-width:1560px;margin:0 auto;padding:24px;display:flex;flex-direction:column;gap:14px}
header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:12px 24px}
.brand{font-size:13px;font-weight:600;color:var(--red)}
h1{margin-top:4px;font-size:23px;line-height:1.25;font-weight:600}
h2{font-size:13.5px;font-weight:600}
.note{font-size:12px;line-height:1.5;color:var(--grey)}
.bar{display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px}
nav,.filters{display:flex;flex-wrap:wrap;gap:8px}
nav button{height:40px;padding:0 16px;border-radius:6px;border:1px solid #D9D4D3;background:#fff;color:var(--ink);font:500 13.5px inherit;font-family:inherit;cursor:pointer}
nav button[aria-current=page]{background:var(--red);border-color:var(--red);color:#fff;font-weight:600}
select{height:40px;padding:0 10px;border:1px solid #D9D4D3;border-radius:6px;background:#fff;font-size:13px;font-family:inherit;color:var(--ink);cursor:pointer;max-width:100%}
select:focus-visible,button:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.stack{display:flex;flex-direction:column;gap:14px}
.tiles{display:grid;gap:10px}
.tile{border:1px solid var(--line);border-radius:8px;overflow:hidden;background:#fff}
.tile .l{padding:7px 8px;background:var(--red);color:#fff;font-size:12px;font-weight:600;text-align:center;white-space:nowrap}
.tile .b{padding:11px 8px;display:flex;flex-direction:column;align-items:center;gap:4px;text-align:center}
.tile .v{font-size:22px;line-height:1.2;font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums}
.tile .s{font-size:11.5px;line-height:1.35;padding:1px 8px;border-radius:4px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:14px}
.card{min-width:0;border:1px solid var(--line);border-radius:8px;padding:16px;display:flex;flex-direction:column;gap:12px;background:#fff}
.card.soft{background:var(--soft)}
.card.warn{border-color:#E8C4C0;background:#FDF7F6}.card.warn h2{color:var(--red)}
.cum{flex-direction:row;flex-wrap:wrap;align-items:center;gap:14px 36px}
.cum p{font-size:12.5px;color:var(--grey)}.cum p:first-child{font-size:13.5px;font-weight:600;color:var(--ink)}
.cum b{font-size:16px;font-weight:600;margin-left:6px;font-variant-numeric:tabular-nums}
.head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:6px 20px}
svg{display:block;width:100%;height:auto;font-family:inherit}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12px;color:var(--grey)}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend i{width:10px;height:10px;border-radius:2px}.legend i.ln{width:14px;height:2px;border-radius:0}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:separate;border-spacing:0}
th{padding:9px 10px;font-size:11.5px;font-weight:600;color:#3B4252;background:#F7EDEB;text-align:left;vertical-align:bottom}
td{padding:9px 10px;border-bottom:1px solid #ECE8E7;font-size:12.5px;font-variant-numeric:tabular-nums}
tbody tr:last-child td{border-bottom:0}
th:first-child,td:first-child{min-width:170px}
th.r,td.r{text-align:right;white-space:nowrap}
.n{font-weight:500}.sub{display:block;font-size:11.5px;font-weight:400;color:var(--grey);margin-top:2px}
.chip{display:inline-block;padding:2px 7px;border-radius:4px;font-weight:500}
.alert{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 14px;font-size:12.5px;border-bottom:1px solid #F1DEDB;padding-bottom:8px}
.alert .w{color:var(--red);font-variant-numeric:tabular-nums}
.hb{display:grid;gap:12px;align-items:center;font-size:12.5px}
.hb>:last-child{text-align:right;font-variant-numeric:tabular-nums}
.hb .t div{border-radius:0 3px 3px 0}
.seg{display:flex;gap:6px}
.seg button{height:36px;padding:0 12px;border:1px solid var(--red);border-radius:6px;background:#fff;color:var(--red);font:500 12.5px inherit;font-family:inherit;cursor:pointer}
.seg button[aria-pressed=true]{background:var(--red);color:#fff}
.wait{flex-grow:1;min-height:150px;display:flex;align-items:center;justify-content:center;text-align:center;background:var(--soft);border-radius:6px;font-size:14px;color:var(--grey)}
@media(max-width:600px){.wrap{padding:12px}.card{padding:12px}h1{font-size:20px}}
</style>
</head>
<body>
<div class="wrap">
<header><div><p class="brand" id="brand"></p><h1 id="title"></h1></div><p class="note" id="upd"></p></header>
<div class="bar"><nav aria-label="Các trang" id="nav"></nav><div class="filters" id="filters"></div></div>
<main id="main" class="stack"></main>
<p class="note" id="foot"></p>
</div>
<script type="application/json" id="data">__PAYLOAD__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById('data').textContent);
const RED = '#9E1B1B', INK = '#1F2430', GREY = '#5B6270', GOOD = '#1E7B4F', PINK = '#E8C4C0';
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const f = x => Math.round(x).toLocaleString('vi-VN'), d = x => f(x) + 'đ';
const nf = (x, n) => x.toFixed(n).replace('.', ',');
const pc = (x, n) => nf(x * 100, n === undefined ? 1 : n) + '%';
const tr = (x, n) => nf(x / 1e6, n === undefined ? 1 : n);
const div = (a, b) => b ? a / b : null, sh = (v, fn) => v == null ? '–' : fn(v);
const chg = (a, b) => b && a != null ? (a / b - 1 >= 0 ? '▲ ' : '▼ ') + pc(Math.abs(a / b - 1)) : '';
// ----- ngày (chuỗi ISO, tính theo UTC để không lệch múi giờ)
const ms = s => Date.parse(s + 'T00:00:00Z'), iso = t => new Date(t).toISOString().slice(0, 10);
const add = (s, n) => iso(ms(s) + n * 864e5), gap = (a, b) => Math.round((ms(b) - ms(a)) / 864e5);
const dm = s => s.slice(8, 10) + '/' + s.slice(5, 7), dmy = s => dm(s) + '/' + s.slice(0, 4);
const monday = s => add(s, -((new Date(ms(s)).getUTCDay() + 6) % 7));
const span = (a, b) => (a.slice(0, 7) === b.slice(0, 7) ? a.slice(8, 10) : dm(a)) + '–' + dm(b);
const monthLen = m => new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7), 0)).getUTCDate();

const ROWS = D.rows.map(r => Object.assign({day: r[0], id: r[1], s: r[2], r: r[3], i: r[4], e: r[5], o: r[6], m: r[7], k: r[8], q: r[9], dt: r[10]}, D.camps[r[1]]));
const DAYS = [...new Set(ROWS.map(r => r.day))].sort();
const HAS_TH = Object.keys(D.th).length > 0;
const CH = {FB: 'Facebook', IG: 'Instagram'};
const sum = (a, k) => a.reduce((t, x) => t + x[k], 0);
const between = (a, b) => ROWS.filter(r => r.day >= a && r.day <= b);
const inCh = (rs, c) => c === 'all' ? rs : rs.filter(r => r.c === c);
function agg(rs) {
  const m = rs.filter(x => x.t === 'Mess'), t = rs.filter(x => x.t === 'TT');
  const a = {s: sum(rs, 's'), i: sum(rs, 'i'), k: sum(rs, 'k'), e: sum(rs, 'e'), m: sum(rs, 'm'), o: sum(rs, 'o'), dt: D.revenue_ok ? sum(rs, 'dt') : 0, ms: sum(m, 's'), mm: sum(m, 'm')};
  a.cpr = div(a.ms, a.mm); a.cr1 = div(a.mm, sum(m, 'q')); a.cpe = div(sum(t, 's'), sum(t, 'e'));
  a.cpm = div(a.s * 1000, a.i); a.ctr = div(a.k, a.i); a.cr2 = div(a.o, a.m); a.cpo = div(a.s, a.o);
  return a;
}
function byCamp(rs) {
  const m = new Map();
  rs.forEach(r => { if (!m.has(r.id)) m.set(r.id, Object.assign({id: r.id, rows: []}, D.camps[r.id])); m.get(r.id).rows.push(r); });
  return [...m.values()].map(c => Object.assign(c, {a: agg(c.rows), reach: sum(c.rows, 'r')}));
}
// ----- chấm ngưỡng: ngưỡng tỉ lệ (CTR, CR1) trong dữ liệu ghi bằng %
const KEY = {cpr: 'cost_per_message', cpm: 'cpm', ctr: 'ctr', cr1: 'cr1'};
function range(k, c, g) {
  const base = (D.th[c] || {})[KEY[k]]; if (!base) return null;
  const o = (D.group_th[g] || {})[KEY[k]] || [null, null];
  return [o[0] == null ? base[0] : o[0], o[1] == null ? base[1] : o[1]];
}
function judge(k, c, g, v) {
  const r = range(k, c, g); if (!r || v == null) return 'na';
  const up = k === 'ctr' || k === 'cr1', x = up ? v * 100 : v;
  return x < r[0] ? (up ? 'bad' : 'good') : x > r[1] ? (up ? 'good' : 'bad') : 'ok';
}
const judgeFreq = v => !D.freq || v == null ? 'na' : v > D.freq[1] ? 'bad' : v < D.freq[0] ? 'good' : 'ok';
const JC = {bad: '#8A1515', good: '#14613C', ok: '#6B4A00', na: INK}, BG = {bad: '#FBD9D5', good: '#D3EEDF', ok: '#FFE9A8', na: 'transparent'};
const JT = {bad: 'Xấu', good: 'Tốt', ok: 'Đạt'};
const chip = (j, t) => '<span class="chip" style="background:' + BG[j] + ';color:' + JC[j] + '">' + esc(t) + '</span>';
function thText(c) {
  if (!HAS_TH) return D.name + ' chưa có ngưỡng cảnh báo, nên dashboard chưa tô màu. Phần này sẽ hoạt động khi team MKT chốt ngưỡng.';
  const n = x => String(x).replace('.', ','), k = r => n(r[0] / 1000) + '–' + n(r[1] / 1000) + 'k', p = r => n(r[0]) + '–' + n(r[1]) + '%';
  const one = x => { const t = D.th[x]; return CH[x] + ': ' + [t.cost_per_message && 'giá tin nhắn ' + k(t.cost_per_message), t.cpm && 'CPM ' + k(t.cpm), t.ctr && 'CTR ' + p(t.ctr), t.cr1 && 'CR1 ' + p(t.cr1)].filter(Boolean).join(', '); };
  const gs = Object.keys(D.group_th).map(g => { const t = D.group_th[g], a = []; if (t.cost_per_message && t.cost_per_message[1] != null) a.push('giá tin nhắn đỏ khi trên ' + n(t.cost_per_message[1] / 1000) + 'k'); if (t.cr1) a.push('CR1 xanh trên ' + n(t.cr1[1]) + '%, đỏ dưới ' + n(t.cr1[0]) + '%'); return g + ': ' + a.join(', ') + '.'; });
  return 'Mức vàng · ' + Object.keys(D.th).filter(x => c === 'all' || x === c).map(one).join(' · ') + '. ' + gs.join(' ') + (D.freq ? ' Tần suất: xanh dưới ' + n(D.freq[0]) + ', vàng ' + n(D.freq[0]) + '–' + n(D.freq[1]) + ', đỏ trên ' + n(D.freq[1]) + '.' : '');
}
// ----- mảnh giao diện
const tile = z => '<div class="tile"><p class="l">' + esc(z.l) + '</p><div class="b"><p class="v" style="color:' + (z.c || INK) + '">' + esc(z.v) + '</p><p class="s" style="background:' + (z.sb || 'transparent') + ';color:' + (z.sc || GREY) + '">' + esc(z.s) + '</p></div></div>';
const tiles = (a, w) => '<div class="tiles" style="grid-template-columns:repeat(auto-fit,minmax(' + w + 'px,1fr))">' + a.map(tile).join('') + '</div>';
const card = (h, body, cls) => '<div class="card ' + (cls || '') + '">' + (h ? '<h2>' + esc(h) + '</h2>' : '') + body + '</div>';
const legend = a => '<div class="legend">' + a.map(x => '<span><i class="' + (x[2] ? 'ln' : '') + '" style="background:' + x[1] + '"></i>' + esc(x[0]) + '</span>').join('') + '</div>';
const table = (cols, rows) => '<div class="scroll"><table><thead><tr>' + cols.map((c, i) => '<th scope="col"' + (i ? ' class="r"' : '') + '>' + esc(c) + '</th>').join('') + '</tr></thead><tbody>' + rows.map(r => '<tr>' + r.map((x, i) => '<td' + (i ? ' class="r"' : '') + '>' + x + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';
const name = (n, sub) => '<span class="n">' + esc(n) + '</span><span class="sub">' + esc(sub) + '</span>';
const small = (v, s) => esc(v) + '<span class="sub">' + esc(s) + '</span>';
const T = (x, y, t, o) => { o = o || {}; return '<text x="' + x + '" y="' + y + '" text-anchor="' + (o.a || 'middle') + '" font-size="12" font-weight="' + (o.w || 400) + '" fill="' + (o.c || GREY) + '">' + esc(t) + '</text>'; };
const G = (y, c, x2) => '<line x1="44" x2="' + (x2 || 650) + '" y1="' + y + '" y2="' + y + '" stroke="' + (c || '#EFEAE9') + '"/>';
const R = (x, y, w, h, c, t) => '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + Math.max(0, h) + '" rx="3" fill="' + c + '"><title>' + esc(t) + '</title></rect>';
const svg = (h, label, s) => '<svg viewBox="0 0 660 ' + h + '" role="img" aria-label="' + esc(label) + '">' + s + '</svg>';
function cols(it, H, label) {
  const n = it.length, cw = 606 / n, bw = Math.min(90, cw * .55), base = H - 28, mx = Math.max(...it.map(z => z.v), 1e-9), bh = base - 34, cx = i => 44 + cw * i + cw / 2;
  return svg(H, label, G(base, '#BDB5B3') + it.map((z, i) => { const h = z.v / mx * bh; return R(cx(i) - bw / 2, base - h, bw, h, z.f || RED, z.n + ': ' + z.t) + T(cx(i), H - 8, z.n, {c: INK, w: 500}) + T(cx(i), base - h - 8, z.t, {c: INK, w: 600}); }).join(''));
}
function combo(pts, H, fm, hi, label) {
  const n = pts.length, cw = 606 / n, bw = Math.min(54, cw * .6), mx = Math.max(...pts.map(p => p.m), 1), ok = pts.map((p, i) => [p, i]).filter(q => q[0].l != null);
  const vs = ok.map(q => q[0].l), lo = Math.min(...vs), up = Math.max(...vs), base = H - 28, bh = H - 150, cx = i => 44 + cw * i + cw / 2, ly = v => 74 - (up > lo ? (v - lo) / (up - lo) : .5) * 38;
  return svg(H, label, G(base, '#BDB5B3') + G(94) +
    pts.map((p, i) => { const h = p.m / mx * bh; return R(cx(i) - bw / 2, base - h, bw, h, i === hi ? RED : PINK, p.x + ': ' + f(p.m) + ' tin nhắn') + T(cx(i), H - 8, p.x, {c: i === hi ? INK : GREY, w: i === hi ? 600 : 400}) + T(cx(i), base - h - 6, f(p.m), {c: INK, w: 500}); }).join('') +
    (ok.length ? '<path d="' + ok.map((q, j) => (j ? 'L' : 'M') + cx(q[1]) + ' ' + ly(q[0].l)).join('') + '" fill="none" stroke="' + INK + '" stroke-width="2" stroke-linejoin="round"/>' : '') +
    ok.map(q => '<circle cx="' + cx(q[1]) + '" cy="' + ly(q[0].l) + '" r="4" fill="' + INK + '" stroke="#fff" stroke-width="2"/>' + T(cx(q[1]), ly(q[0].l) - 11, fm(q[0].l), {c: INK, w: 600})).join(''));
}
const groupsOf = rs => [...new Set(rs.map(x => x.g))].map(g => Object.assign({n: g}, agg(rs.filter(x => x.g === g)))).sort((a, b) => b.s - a.s);
const groupChart = gs => gs.length > 1 ? cols(gs.map(g => ({n: g.n, v: g.s, t: g.s >= 1e7 ? tr(g.s) + 'tr' : d(g.s)})), 230, 'Chi tiêu theo nhóm nội dung') : '<p class="note">Đang có ' + gs.length + ' nhóm nên chưa vẽ biểu đồ so sánh.</p>';
const planOf = m => D.plan && m >= D.plan.since ? D.plan.daily : null;
const planCh = (m, c) => { const p = planOf(m); return !p ? 0 : c === 'all' ? Object.values(p).reduce((a, b) => a + b, 0) : p[c] || 0; };
const orderNote = () => '<p class="note">' + esc(D.revenue_ok ? D.purchase_note + ' Khi nối dữ liệu Pancake/sale sẽ thay lại.' : 'Đơn chốt tạm lấy từ “Lượt mua” Meta ghi nhận. Doanh thu chờ dữ liệu từ Pancake/sale.') + '</p>';
const dtTile = a => ({l: 'Ads / Doanh thu', v: a.dt ? pc(a.s / a.dt) : 'Chờ dữ liệu', c: a.dt ? INK : GREY, s: a.dt ? 'Doanh thu tạm: ' + tr(a.dt) + 'tr' : 'Nguồn: Pancake/sale'});

// ----- trạng thái và bộ lọc
const WEEKS = [...new Set(DAYS.map(monday))].sort(), MONTHS = [...new Set(DAYS.map(x => x.slice(0, 7)))].sort();
const weekEnd = w => { const e = add(w, 6); return e > D.as_of ? D.as_of : e; };
const fullWeeks = WEEKS.filter(w => add(w, 6) <= D.as_of);
const ST = {tab: 'ngay', kenh: 'all', ngay: D.as_of, loai: 'all', nhom: 'all', tuan: fullWeeks[fullWeeks.length - 1] || WEEKS[WEEKS.length - 1], thang: D.as_of.slice(0, 7), xep: 'cpr'};
const pick = (k, label, opts) => '<select data-k="' + k + '" aria-label="' + esc(label) + '">' + opts.map(o => '<option value="' + esc(o[0]) + '"' + (o[0] === ST[k] ? ' selected' : '') + '>' + esc(o[1]) + '</option>').join('') + '</select>';
const chPick = () => pick('kenh', 'Kênh', [['all', 'Kênh: Tất cả'], ['FB', 'Facebook'], ['IG', 'Instagram'], ['TK', 'TikTok (chờ dữ liệu)']]);
const tiktok = () => '<section class="card soft" style="padding:28px"><h2 style="font-size:18px">TikTok đang chờ dữ liệu ads</h2><p style="font-size:14px;line-height:1.6;color:#3B4252">Khi có dữ liệu, trang này sẽ hiện các chỉ số dưới đây. Kế hoạch: ' + (D.plan && D.plan.tiktok ? d(D.plan.tiktok) + '/ngày' : 'chưa xác định') + '.</p>' +
  tiles(['Chi tiêu', 'Lượt xem', 'Xem 3 giây đầu', 'CTR', 'CPC', 'Inbox / click', 'Chi phí / kết quả'].map(l => ({l, v: '–', c: GREY, s: 'Chờ dữ liệu'})), 150) + '</section>';

// ----- trang Hằng ngày
function pageDay() {
  const c = ST.kenh, day = ST.ngay, y = add(day, -1), m = day.slice(0, 7);
  const sel = x => inCh(between(x, x), c).filter(r => (ST.loai === 'all' || r.t === ST.loai) && (ST.nhom === 'all' || r.g === ST.nhom));
  const rows = sel(day), a = agg(rows), b = agg(sel(y));
  const cmp = (k, good) => { const t = chg(a[k], b[k]); return {s: t ? t + ' so với ' + dm(y) : 'Không có số ' + dm(y), sc: !t || good === undefined || a[k] === b[k] ? GREY : (a[k] > b[k]) === good ? GOOD : RED}; };
  const q = (l, k, fn) => { const g = ST.nhom === 'all' ? '' : ST.nhom, j = c === 'all' ? 'na' : judge(k, c, g, a[k]); return {l, v: sh(a[k], fn), s: j !== 'na' ? JT[j] + ' · theo ngưỡng ' + c : !HAS_TH ? 'Chưa có ngưỡng' : c === 'all' ? 'Chọn kênh để chấm ngưỡng' : 'Chưa có số', sc: j === 'na' ? GREY : JC[j], sb: BG[j]}; };
  const t1 = [Object.assign({l: 'Chi tiêu', v: d(a.s), c: RED}, cmp('s')), Object.assign({l: 'Tin nhắn', v: f(a.m)}, cmp('m', true)), q('Giá tin nhắn · Mess', 'cpr', d), q('CPM', 'cpm', d), q('CTR', 'ctr', v => pc(v, 2)), q('CR1 · click → mess', 'cr1', pc1), Object.assign({l: 'Tương tác', v: f(a.e)}, cmp('e', true)), {l: 'Giá tương tác · TT', v: sh(a.cpe, d), s: a.cpe == null ? 'Không có bài TT' : 'Chưa có ngưỡng'}];
  const t2 = [{l: 'Đơn chốt', v: f(a.o), s: 'Tạm lấy lượt mua Meta'}, {l: 'CR2 · mess → chốt', v: sh(a.cr2, pc1), s: 'Chưa có ngưỡng'}, {l: 'Chi phí / đơn', v: sh(a.cpo, d), s: a.o ? 'Chi tiêu / đơn chốt' : 'Chưa có đơn trong ngày'}, {l: 'Doanh thu ads', v: a.dt ? d(a.dt) : 'Chờ dữ liệu', c: a.dt ? INK : GREY, s: a.dt ? 'Tạm: giá trị lượt mua Meta' : 'Nguồn: Pancake/sale'}];
  if (c === 'IG') { const fo = D.follows[day], ig = sum(inCh(between(day, day), 'IG'), 's'); t2.push({l: 'Lượt follow mới', v: fo == null ? 'Chưa có' : f(fo), c: fo == null ? GREY : INK, s: fo == null ? 'Sheet chưa nhập ngày này' : 'Toàn bộ bài IG'}, {l: 'Chi phí / follow', v: fo ? d(ig / fo) : '–', s: 'Chi tiêu IG / follow mới'}); }
  const n = +day.slice(8, 10), sp = sum(inCh(between(m + '-01', day), c), 's'), P = planCh(m, c);
  const cum = [['Tổng chi phí ads', d(sp), RED], ['Trung bình / ngày', d(sp / n), INK]].concat(P ? [['Kế hoạch / ngày', d(P), INK], ['Kế hoạch lũy kế', d(P * n), INK], ['Thực tế / kế hoạch', pc(sp / (P * n)), sp / (P * n) > 1.1 ? RED : INK]] : [['Kế hoạch', 'Chưa xác định', GREY]]);
  const last7 = [6, 5, 4, 3, 2, 1, 0].map(i => add(day, -i)), ag = last7.map(x => agg(sel(x))), mx = Math.max(...ag.map(x => x.s), 1), cw = 606 / 7;
  const c1 = svg(230, 'Chi tiêu theo ngày', G(202, '#BDB5B3') + ag.map((x, i) => { const h = x.s / mx * 165, cx = 44 + cw * i + cw / 2; return R(cx - 26, 202 - h, 52, h, i === 6 ? RED : PINK, dm(last7[i]) + ': ' + d(x.s)) + T(cx, 222, dm(last7[i]), {c: i === 6 ? INK : GREY, w: i === 6 ? 600 : 400}) + T(cx, 196 - h, mx >= 1e6 ? tr(x.s, 2) + 'tr' : f(x.s / 1000) + 'k', {c: INK, w: 500}); }).join(''));
  const c2 = combo(ag.map((x, i) => ({x: dm(last7[i]), m: x.m, l: x.cr1})), 230, pc1, 6, 'Số tin nhắn và CR1 theo ngày');
  const gs = groupsOf(rows);
  const types = [...new Set(rows.map(x => x.t))].map(t => { const a2 = agg(rows.filter(x => x.t === t)), k = t === 'Mess' ? ['tin nhắn', a2.m] : t === 'TT' ? ['tương tác', a2.e] : ['click', a2.k]; return [esc(t + ' · ' + k[0]), d(a2.s), f(k[1]), '<b>' + sh(div(a2.s, k[1]), d) + '</b>']; });
  const all = between(day, day).filter(r => (ST.loai === 'all' || r.t === ST.loai) && (ST.nhom === 'all' || r.g === ST.nhom)), ts = sum(all, 's');
  const plat = [['Facebook', 'FB', RED], ['Instagram', 'IG', '#D9897F']].map(p => { const s = sum(inCh(all, p[1]), 's'); return [p[0], p[2], ts ? s / ts * 100 : 0, d(s) + ' · ' + pc(ts ? s / ts : 0)]; }).concat([['TikTok', '#BDB5B3', 0, 'Chờ dữ liệu']]);
  const al = [];
  const tb = byCamp(rows).filter(x => x.a.s > 0).sort((x, z) => z.a.s - x.a.s).map(x => {
    const v = x.a, dr = gap(x.st, day) + 1, L = dr < D.learning_days, mess = x.t === 'Mess', fq = div(v.i, x.reach);
    const j = k => L || !mess ? 'na' : judge(k, x.c, x.g, v[k]);
    const J = {cpr: HAS_TH && mess && !L && !v.m ? 'bad' : j('cpr'), cpm: j('cpm'), ctr: j('ctr'), cr1: j('cr1'), fq: L ? 'na' : judgeFreq(fq)}, w = [];
    if (J.cpr === 'bad') w.push(v.m ? 'giá tin nhắn ' + d(v.cpr) : '0 tin nhắn');
    if (J.cpm === 'bad') w.push('CPM ' + d(v.cpm)); if (J.ctr === 'bad') w.push('CTR ' + pc(v.ctr, 2)); if (J.cr1 === 'bad' && v.m) w.push('CR1 ' + pc(v.cr1)); if (J.fq === 'bad') w.push('tần suất ' + nf(fq, 2));
    if (w.length) al.push({n: x.n, c: x.c, w: w.join(' · '), z: (J.cpr === 'bad' ? 10 : 0) + w.length});
    return [name(x.n, [x.c, x.t, x.g, x.code && 'mã ' + x.code, L && 'Máy đang học'].filter(Boolean).join(' · ')), f(dr), f(v.s), f(v.m), chip(J.cpr, sh(mess ? v.cpr : null, f)), chip(J.cpm, sh(v.cpm, f)), chip(J.ctr, sh(v.ctr, z => pc(z, 2))), f(sum(x.rows, 'q')), chip(J.cr1, sh(mess ? v.cr1 : null, pc1)), v.o ? sh(v.cr2, pc1) : '–', sh(v.cpo, f), v.dt ? f(v.dt) : '–', v.dt ? pc(v.s / v.dt) : '–', chip(J.fq, sh(fq, z => nf(z, 2)))];
  });
  al.sort((x, z) => z.z - x.z);
  if (!rows.length) return '<p class="wait">Không có số liệu ngày ' + dmy(day) + ' với bộ lọc đang chọn.</p>';
  return tiles(t1, 150) + tiles(t2, 200) +
    '<section class="card soft cum"><p>Lũy kế tháng ' + (+m.slice(5)) + ' · ' + span(m + '-01', day) + (c === 'all' ? ' · FB + IG' : ' · ' + c) + '</p>' + cum.map(k => '<p>' + esc(k[0]) + ' <b style="color:' + k[2] + '">' + esc(k[1]) + '</b></p>').join('') + '</section>' +
    '<section class="two">' + card('Chi tiêu theo ngày · 7 ngày gần nhất', c1) + card('Số tin nhắn và CR1 · 7 ngày gần nhất', c2 + legend([['Tin nhắn', PINK], ['CR1 (click → mess)', INK, 1]])) + '</section>' +
    '<section class="two">' + card('Chi tiêu theo nhóm nội dung', groupChart(gs) + table(['Nhóm', '% chi', 'Tin nhắn', 'Giá tin nhắn', 'CR1'], gs.map(g => [esc(g.n), pc(div(g.s, a.s) || 0), f(g.m), '<b>' + sh(g.cpr, d) + '</b>', sh(g.cr1, pc1)]))) +
    card('Cảnh báo · ' + (!HAS_TH ? 'chưa có ngưỡng' : al.length ? al.length + ' chiến dịch ngoài ngưỡng' : 'không có chiến dịch ngoài ngưỡng'), al.map(x => '<div class="alert"><span><span class="n">' + esc(x.n) + '</span> <span style="color:' + GREY + '">· ' + x.c + '</span></span><span class="w">' + esc(x.w) + '</span></div>').join('') + '<p class="note" style="margin-top:auto">' + esc(thText(c)) + '</p>', 'warn') + '</section>' +
    '<section class="two">' + card('Hiệu quả theo loại ads', table(['Loại · kết quả', 'Chi tiêu', 'Kết quả', 'Chi phí / kết quả'], types)) +
    card('Tỷ trọng chi tiêu theo nền tảng', plat.map(p => '<div class="hb" style="grid-template-columns:80px minmax(0,1fr) 150px"><span class="n">' + p[0] + '</span><div class="t"><div style="height:12px;width:' + p[2] + '%;background:' + p[1] + '"></div></div><span>' + esc(p[3]) + '</span></div>').join('')) + '</section>' +
    '<section class="card"><div class="head"><h2>Chi tiết theo chiến dịch · ' + tb.length + ' chiến dịch</h2><p class="note">' + (HAS_TH ? chip('good', 'Xanh') + ' tốt · ' + chip('ok', 'Vàng') + ' đạt · ' + chip('bad', 'Đỏ') + ' xấu · không tô: bài không phải Mess hoặc bài chạy dưới ' + D.learning_days + ' ngày (máy đang học)' : 'Chưa tô màu vì chưa có ngưỡng') + '</p></div>' +
    table(['Chiến dịch', 'Số ngày chạy', 'Chi tiêu', 'Tin nhắn', 'Giá tin nhắn', 'CPM', 'CTR', 'Nhấp liên kết', 'CR1', 'CR2', 'Chi phí / đơn', 'Doanh thu', 'Ads / DT', 'Tần suất'], tb) +
    '<p class="note">CR1 = tin nhắn / lượt nhấp vào liên kết (có thể vượt 100% khi khách nhắn tin mà không bấm liên kết) · CR2 = đơn chốt / tin nhắn · tần suất = hiển thị / tiếp cận trong ngày.</p>' + orderNote() + '</section>';
}
function pc1(x) { return pc(x); }

// ----- trang Theo tuần (tuần đang chạy: so với cùng số ngày của tuần trước)
function pageWeek() {
  const c = ST.kenh, w = ST.tuan, e = weekEnd(w), n = gap(w, e) + 1, pw = add(w, -7), pe = add(pw, n - 1);
  const cur = inCh(between(w, e), c), old = inCh(between(pw, pe), c), a = agg(cur), b = agg(old), prevTxt = n < 7 ? 'cùng ' + n + ' ngày tuần trước' : 'tuần trước';
  if (!cur.length) return '<p class="wait">Không có số liệu tuần ' + span(w, e) + ' với bộ lọc đang chọn.</p>';
  const t = (l, k, fn, good) => { const x = chg(a[k], b[k]); return {l, v: sh(a[k], fn), c: k === 's' ? RED : INK, s: x ? x + ' so với ' + prevTxt : 'Tuần trước không có số', sc: !x || good === undefined || a[k] === b[k] ? GREY : (a[k] > b[k]) === good ? GOOD : RED}; };
  const pp = a.cr2 != null && b.cr2 != null ? (a.cr2 >= b.cr2 ? '▲ ' : '▼ ') + nf(Math.abs(a.cr2 - b.cr2) * 100, 1) + ' điểm % so với ' + prevTxt : 'Tuần trước không có số';
  const t1 = [t('Chi phí tuần', 's', d), t('Tổng tin nhắn', 'm', f, true), t('Giá tin nhắn TB', 'cpr', d, false), t('Đơn chốt', 'o', f, true), {l: 'CR2 · mess → chốt', v: sh(a.cr2, pc1), s: pp, sc: a.cr2 == null || b.cr2 == null ? GREY : a.cr2 >= b.cr2 ? GOOD : RED}, dtTile(a)];
  const ws = WEEKS.filter(x => x <= w).slice(-6), c1 = combo(ws.map(x => { const v = agg(inCh(between(x, weekEnd(x)), c)); return {x: span(x, weekEnd(x)), m: v.m, l: v.cpr}; }), 300, v => nf(v / 1000, 1) + 'k', ws.length - 1, 'Tin nhắn và giá tin nhắn theo tuần');
  const prev = new Map(byCamp(old).map(x => [x.id, x.a]));
  const L0 = byCamp(cur).filter(x => x.a.s > 0).map(x => {
    const v = x.a, y = prev.get(x.id), had = y && y.s > 0, L = gap(x.st, e) + 1 < D.learning_days, mess = x.t === 'Mess', j = k => L || !mess ? 'na' : judge(k, x.c, x.g, v[k]);
    const jc = HAS_TH && mess && !L && !v.m ? 'bad' : j('cpr'), st = L ? 'Máy đang học' : jc === 'na' ? (mess ? 'Chưa có ngưỡng' : 'Không chấm') : JT[jc];
    return {x, v, jc, s2: k => had ? chg(v[k], y[k]) || '–' : 'Bài mới', jt: j('ctr'), j1: j('cr1'), st, grey: L || jc === 'na', mess};
  }).sort((p, q) => q.v.s - p.v.s);
  const key = ST.xep, rk = L0.filter(r => r.mess).sort((p, q) => (p.v[key] == null ? 1e12 : p.v[key]) - (q.v[key] == null ? 1e12 : q.v[key])), mx = Math.max(...rk.map(r => r.v[key] || 0), 1);
  const rank = rk.map(r => '<div class="hb" style="grid-template-columns:minmax(0,250px) minmax(0,1fr) 84px"><span>' + esc(r.x.n) + ' · ' + r.x.c + '</span><div class="t"><div style="height:14px;width:' + (r.v[key] || 0) / mx * 100 + '%;background:' + (key === 'cpo' || r.grey ? '#A9A3A1' : {good: GOOD, ok: '#E0A526', bad: RED}[r.jc]) + '"></div></div><span style="font-weight:600">' + (r.v[key] == null ? (key === 'cpo' ? 'Chưa có đơn' : '0 tin nhắn') : d(r.v[key])) + '</span></div>').join('');
  const btn = (k, l) => '<button type="button" data-xep="' + k + '" aria-pressed="' + (ST.xep === k) + '">' + l + '</button>';
  return tiles(t1, 190) + '<section class="two">' +
    card('Xu hướng tin nhắn và giá tin nhắn · ' + ws.length + ' tuần gần nhất', c1 + legend([['Tổng tin nhắn', PINK], ['Giá tin nhắn', INK, 1]]) + (n < 7 ? '<p class="note">Tuần ' + span(w, e) + ' đang chạy, mới có ' + n + ' ngày.</p>' : '')) +
    card('', '<div class="head"><h2>Xếp hạng ' + (key === 'cpr' ? 'giá tin nhắn' : 'chi phí / đơn') + ' theo bài · thấp đến cao</h2><div class="seg">' + btn('cpr', 'Giá tin nhắn') + btn('cpo', 'Chi phí / đơn') + '</div></div><div class="stack" style="gap:9px">' + rank + '</div>' + legend([['Tốt', GOOD], ['Đạt', '#E0A526'], ['Xấu', RED], ['Chưa chấm', '#A9A3A1']])) + '</section>' +
    card('Chi tiết từng bài · tuần ' + span(w, e) + ' so với ' + span(pw, pe), table(['Bài', 'Chi phí tuần', 'Tin nhắn', 'Giá tin nhắn', 'CTR', 'CR1', 'Đơn chốt', 'CR2', 'Trạng thái'], L0.map(r => [name(r.x.n, [r.x.c, r.x.t, r.x.g, r.x.code && 'mã ' + r.x.code].filter(Boolean).join(' · ')), small(d(r.v.s), r.s2('s')), small(f(r.v.m), r.s2('m')), chip(r.jc, sh(r.mess ? r.v.cpr : null, d)) + '<span class="sub">' + esc(r.mess ? r.s2('cpr') : '–') + '</span>', chip(r.jt, sh(r.v.ctr, z => pc(z, 2))), chip(r.j1, sh(r.mess ? r.v.cr1 : null, pc1)), f(r.v.o), r.v.o ? sh(r.v.cr2, pc1) : '–', '<span class="chip" style="background:' + (r.grey ? '#ECEAEA' : BG[r.jc]) + ';color:' + (r.grey ? '#3B4252' : JC[r.jc]) + '">' + r.st + '</span>'])) +
    '<p class="note">Dòng nhỏ dưới mỗi số là mức tăng/giảm so với ' + prevTxt + '. Trạng thái chấm theo giá tin nhắn. ' + esc(thText(c)) + '</p>' + (D.first > add(ws[0], -7) ? '<p class="note">Sheet có dữ liệu ' + esc(D.name) + ' từ ' + dmy(D.first) + '.</p>' : '') + orderNote());
}

// ----- trang Tổng quan tháng
function pageMonth() {
  const c = ST.kenh, m = ST.thang, M = monthLen(m), live = m === D.as_of.slice(0, 7), e = live ? D.as_of : m + '-' + M, N = +e.slice(8, 10), from = m + '-01', lab = 'tháng ' + (+m.slice(5));
  const whole = between(from, e), rows = inCh(whole, c), a = agg(rows), P = planCh(m, c), bud = P * M, fc = a.s / N * M, rng = span(from, e);
  if (!rows.length) return '<p class="wait">Không có số liệu ' + lab + ' với bộ lọc đang chọn.</p>';
  const j = c === 'all' ? 'na' : judge('cpr', c, '', a.cpr);
  const t1 = [{l: 'Chi phí ads lũy kế', v: tr(a.s, 2) + 'tr', c: RED, s: P ? pc(a.s / bud) + ' kế hoạch · ' + pc(N / M) + ' thời gian' : rng}, {l: live ? 'Dự báo cả tháng' : 'Cả tháng', v: tr(fc, 2) + 'tr', s: P ? 'Kế hoạch ' + tr(bud, 2) + 'tr · ' + chg(fc, bud) : 'Chưa có kế hoạch'}, {l: 'Ads TB / ngày', v: d(a.s / N), s: P ? 'Kế hoạch ' + d(P) : N + ' ngày'}, {l: 'Tổng tin nhắn', v: f(a.m), s: 'TB ' + nf(a.m / N, 1) + ' tin nhắn/ngày'},
    {l: 'Giá tin nhắn TB', v: sh(a.cpr, d), s: j === 'na' ? (HAS_TH ? 'Chọn kênh để chấm ngưỡng' : 'Chưa có ngưỡng') : JT[j] + ' · theo ngưỡng ' + c, sc: j === 'na' ? GREY : JC[j], sb: BG[j]}, {l: 'Tổng đơn chốt', v: f(a.o), s: 'Tạm lấy lượt mua Meta'}, {l: 'CR2 · mess → chốt', v: sh(a.cr2, pc1), s: 'Chưa có ngưỡng'}, dtTile(a)];
  let q = 0; const cu = Array.from({length: N}, (_, i) => { const x = m + '-' + String(i + 1).padStart(2, '0'); return q += sum(rows.filter(r => r.day === x), 's'); });
  const top = Math.max(fc, bud, 1), raw = top / 5, p10 = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 4, 5, 10].map(k => k * p10).find(s => s >= raw), mxv = Math.ceil(top * 1.08 / step) * step, X = n => 44 + n / M * 540, Y = v => 258 - v / mxv * 236;
  let s = ''; for (let v = 0; v <= mxv + 1; v += step) s += G(Y(v), v ? '#EFEAE9' : '#BDB5B3', 584) + T(38, Y(v) + 4, String(+(v / 1e6).toFixed(2)).replace('.', ','), {a: 'end'});
  [1, 5, 10, 15, 20, 25, M].forEach(n => { s += T(X(n), 280, String(n).padStart(2, '0') + '/' + m.slice(5)); });
  const line = (p, col, w, dash) => '<path d="' + p + '" fill="none" stroke="' + col + '" stroke-width="' + w + '"' + (dash ? ' stroke-dasharray="5 4"' : '') + ' stroke-linejoin="round"/>';
  if (P) s += line('M' + X(0) + ' ' + Y(0) + 'L' + X(M) + ' ' + Y(bud), '#8C8583', 1.5);
  if (N < M) s += line('M' + X(N) + ' ' + Y(a.s) + 'L' + X(M) + ' ' + Y(fc), '#E0A9A3', 2.5, 1);
  s += line('M' + X(0) + ' ' + Y(0) + cu.map((v, i) => 'L' + X(i + 1) + ' ' + Y(v)).join(''), RED, 2.5) + '<circle cx="' + X(N) + '" cy="' + Y(a.s) + '" r="4" fill="' + INK + '" stroke="#fff" stroke-width="2"/>';
  // nhãn kế hoạch và dự báo ở mép phải: đẩy ra để không chồng chữ
  let yk = Y(bud) + 4, yd = Y(fc) + 4; if (P && Math.abs(yk - yd) < 15) { const up = yk <= yd, mid = (yk + yd) / 2; yk = mid + (up ? -8 : 8); yd = mid + (up ? 8 : -8); }
  if (P) s += T(590, yk, 'KH ' + tr(bud, 2), {a: 'start', c: INK, w: 500});
  s += T(590, yd, (N < M ? 'DB ' : '') + tr(fc, 2), {a: 'start', c: RED, w: 500}); if (N < M) s += T(X(N) - 2, Y(a.s) + 22, tr(a.s, 2), {a: 'start', c: RED, w: 600});
  // chi phí theo tháng và kênh: 6 tháng tới tháng đang xem
  const cs = c === 'all' ? ['FB', 'IG'] : [c], colr = {FB: RED, IG: '#D9897F'}, mon = MONTHS.filter(x => x <= m).slice(-6).map(x => { const rs = ROWS.filter(r => r.day.slice(0, 7) === x); return {x, v: cs.map(k => sum(inCh(rs, k), 's')), a: agg(inCh(rs, c))}; });
  const big = Math.max(...mon.map(z => Math.max(...z.v)), 1), gw = 606 / mon.length, bw = Math.min(64, (gw - 16) / cs.length - 4), mLab = x => 'T' + (+x.slice(5)) + (x === D.as_of.slice(0, 7) ? '*' : '');
  const c2 = svg(290, 'Chi phí ads theo tháng và kênh', G(250, '#BDB5B3') + mon.map((z, i) => { const cx = 44 + gw * i + gw / 2, w = cs.length * bw + (cs.length - 1) * 8; return cs.map((k, n) => { const h = z.v[n] / big * 205, x = cx - w / 2 + n * (bw + 8); return R(x, 250 - h, bw, h, colr[k], mLab(z.x) + ' · ' + CH[k] + ': ' + d(z.v[n])) + T(x + bw / 2, 243 - h, tr(z.v[n]), {c: INK, w: 600}); }).join('') + T(cx, 272, mLab(z.x) + ' · ' + tr(z.v.reduce((p, v) => p + v, 0)), {c: INK, w: 500}); }).join(''));
  const rv = mon.filter(z => z.a.dt).map(z => ({n: mLab(z.x), v: z.a.s / z.a.dt, t: pc(z.a.s / z.a.dt), f: z.x === m ? RED : PINK}));
  const gs = groupsOf(rows), p1 = planOf(m), pr = (n, p, v) => [esc(n), d(p * M), d(p * N), '<b>' + d(v) + '</b>', pc(v / (p * N))];
  const tk = D.plan && D.plan.tiktok && m >= D.plan.since ? D.plan.tiktok : 0;
  const plan = p1 ? Object.keys(p1).map(k => pr(CH[k] + ' · ' + (D.plan.notes[k] || d(p1[k]) + '/ngày'), p1[k], sum(inCh(whole, k), 's'))).concat([pr('Tổng ' + D.name + ' (trừ TikTok) · ' + d(planCh(m, 'all')) + '/ngày', planCh(m, 'all'), sum(whole, 's'))]) : [['Facebook + Instagram', 'Chưa xác định', '–', '<b>' + d(sum(whole, 's')) + '</b>', '–']];
  plan.push(tk ? ['TikTok · ' + d(tk) + '/ngày', d(tk * M), d(tk * N), 'Chờ dữ liệu', '–'] : ['TikTok', 'Chưa xác định', '–', 'Chờ dữ liệu', '–']);
  const star = mon.some(z => z.x === D.as_of.slice(0, 7)) ? '* tính đến ' + dm(D.as_of) + '. ' : '';
  return tiles(t1, 160) + '<section class="two">' +
    card('Chi tiêu lũy kế ' + lab + (P ? ' so với kế hoạch' : '') + ' (triệu đồng)', svg(290, 'Chi tiêu lũy kế ' + lab, s) + legend([['Thực tế lũy kế', RED, 1]].concat(N < M ? [['Dự báo theo tốc độ hiện tại', '#E0A9A3', 1]] : [], P ? [['Kế hoạch lũy kế', '#8C8583', 1]] : []))) +
    card('Chi phí ads theo tháng và kênh (triệu đồng)', c2 + legend([['Facebook', RED], ['Instagram', '#D9897F'], ['TikTok (chờ dữ liệu)', '#BDB5B3']]) + '<p class="note">' + star + 'Cạnh tên tháng là tổng. Sheet có dữ liệu từ ' + dmy(D.first) + '.</p>') + '</section>' +
    '<section class="two">' + (rv.length ? card('Ads / Doanh thu theo tháng · số tạm', cols(rv, 330, 'Ads trên doanh thu theo tháng') + '<p class="note">' + star + 'Doanh thu tạm lấy theo giá trị lượt mua Meta ghi nhận, chưa đủ hết đơn, nên tỷ lệ thật có thể thấp hơn.</p>') : card('Ads / Doanh thu theo tháng', '<div class="wait">Chờ dữ liệu doanh thu từ Pancake/sale</div>')) +
    card('Chi tiêu theo nhóm nội dung · ' + rng, groupChart(gs) + table(['Nhóm', '% chi', 'Tin nhắn', 'Giá tin nhắn', 'Đơn chốt'], gs.map(g => [esc(g.n), pc(div(g.s, a.s) || 0), f(g.m), '<b>' + sh(g.cpr, d) + '</b>', f(g.o)]))) + '</section>' +
    card('Chi tiêu lũy kế so với kế hoạch · ' + rng, table(['Kênh', 'Kế hoạch tháng', 'Kế hoạch lũy kế', 'Thực tế lũy kế', 'Thực tế / kế hoạch'], plan)) + orderNote();
}

// ----- khung
const TABS = {ngay: ['Hằng ngày', 'Báo cáo chi phí Ads hằng ngày'], tuan: ['Theo tuần', 'Báo cáo chi phí Ads theo tuần'], thang: ['Tổng quan tháng', '']};
function filters() {
  if (ST.tab === 'tuan') return pick('tuan', 'Tuần', WEEKS.slice().reverse().map(w => [w, 'Tuần ' + span(w, weekEnd(w)) + '/' + weekEnd(w).slice(0, 4) + (add(w, 6) > D.as_of ? ' (đang chạy)' : '')])) + chPick();
  if (ST.tab === 'thang') return pick('thang', 'Tháng', MONTHS.slice().reverse().map(m => [m, 'Tháng ' + m.slice(5) + '/' + m.slice(0, 4)])) + chPick();
  const L = {Mess: 'Mess · tin nhắn', TT: 'TT · tương tác'};
  return pick('ngay', 'Ngày', DAYS.slice().reverse().map(x => [x, dmy(x)])) + chPick() +
    pick('loai', 'Loại ads', [['all', 'Loại ads: Tất cả']].concat([...new Set(D.camps.map(x => x.t))].map(t => [t, L[t] || t + (D.types[t] ? ' · ' + D.types[t].toLowerCase() : '')]))) +
    pick('nhom', 'Nhóm nội dung', [['all', 'Nhóm nội dung: Tất cả']].concat([...new Set(D.camps.map(x => x.g))].map(g => [g, g])));
}
function draw() {
  const $ = id => document.getElementById(id);
  $('title').textContent = ST.tab === 'thang' ? 'Tổng quan chi phí Ads tháng ' + ST.thang.slice(5) + '/' + ST.thang.slice(0, 4) : TABS[ST.tab][1];
  $('nav').innerHTML = Object.keys(TABS).map(k => '<button type="button" data-tab="' + k + '"' + (ST.tab === k ? ' aria-current="page"' : '') + '>' + TABS[k][0] + '</button>').join('');
  $('filters').innerHTML = filters();
  $('main').innerHTML = !ROWS.length ? '<p class="wait">Chưa có số liệu ads.</p>' : ST.kenh === 'TK' ? tiktok() : ST.tab === 'tuan' ? pageWeek() : ST.tab === 'thang' ? pageMonth() : pageDay();
  document.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => { ST.tab = b.dataset.tab; draw(); }));
  document.querySelectorAll('[data-k]').forEach(x => x.addEventListener('change', () => { ST[x.dataset.k] = x.value; draw(); }));
  document.querySelectorAll('[data-xep]').forEach(b => b.addEventListener('click', () => { ST.xep = b.dataset.xep; draw(); }));
}
document.title = 'Chi phí Ads ' + D.name;
document.getElementById('brand').textContent = 'NYNA House · ' + D.name;
document.getElementById('upd').textContent = 'Số liệu đến ' + dmy(D.as_of) + ' · nguồn: ' + D.source + (D.read_at ? ' · đọc sheet lúc ' + D.read_at : '');
document.getElementById('foot').textContent = [D.fee_note, D.warnings.length ? 'Lưu ý dữ liệu sheet: ' + D.warnings.join('; ') + '.' : '', D.expires ? 'Tạo lúc ' + D.generated + ', link hết hạn lúc ' + D.expires + '.' : ''].filter(Boolean).join(' ');
draw();
</script>
</body>
</html>
"""


def render_house_html(payload: dict) -> str:
    return TEMPLATE.replace("__PAYLOAD__", embed_json(payload), 1)
