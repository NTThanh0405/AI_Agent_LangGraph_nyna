# app/agent/tools/ads_template.py
# Template HTML của dashboard CHI PHÍ ADS (bố cục theo bản mẫu "Dashboard Chi phí Ads NYNA Coffee" của Marketing):
#   - Trang "Tổng quan tháng": 4 thẻ KPI, bộ lọc thời gian (từ ngày – đến ngày), chi tiêu lũy kế
#     so với kế hoạch/ngân sách + dự báo, chi phí 6 tháng theo page, Ads / Doanh thu theo tháng, nhóm nội dung lũy kế tháng, chiến dịch ngoài ngưỡng của ngày mới nhất.
#   - Trang "Hằng ngày": chọn ngày + lọc page / loại ads / nhóm nội dung; 8 thẻ chỉ số so với hôm trước (chấm theo
#     ngưỡng), tiến độ tháng, 7 ngày gần nhất, hiệu quả theo loại ads, bảng nhóm & chiến dịch, cảnh báo.
# Dữ liệu (ads_dashboard.build_payload) nhúng bằng embed_json (thoát < > & U+2028/2029) trong
# <script type="application/json">; JS chỉ đọc JSON, mọi chữ đưa vào HTML đều qua esc(). Không gọi server.
# Công thức trong JS giống ads_metrics.py (cộng trước chia sau, chấm theo ngưỡng [thấp, cao]); đổi một bên phải
# đổi bên kia (tests/test_ads_dashboard.py chạy JS bằng node nếu máy có node).

from app.agent.tools.dashboard_template import embed_json

TEMPLATE = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<title>Dashboard chi phí Ads NYNA Coffee</title>
<style>
:root{--red:#9E1B1B;--ink:#1F2430;--grey:#6B7280;--good:#1E7B4F;--line:#E6E1E0;--soft:#F7EDEB}
*{box-sizing:border-box}
body{margin:0;background:#EFEDEC;font-family:Inter,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink)}
.wrap{max-width:1440px;margin:0 auto;padding:16px}
.top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:8px;margin-bottom:10px}
.brand{margin:0;font-size:11px;font-weight:600;color:var(--red);letter-spacing:.12em;text-transform:uppercase}
h1{margin:2px 0 0;font-size:20px;font-weight:600}
h1 small{font-weight:400;color:var(--grey);font-size:14px}
.upd{margin:0;font-size:12px;color:var(--grey)}
.tabs{display:flex;gap:6px;margin:0 0 12px}
.tabs button{border:1px solid #D9D4D3;background:#fff;border-radius:6px;padding:8px 14px;font:500 13px inherit;cursor:pointer;color:var(--ink)}
.tabs button.on{background:var(--red);border-color:var(--red);color:#fff}
.page[hidden]{display:none}
.page{background:#fff;border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.1);padding:16px;display:flex;flex-direction:column;gap:12px}
.grid{display:grid;gap:12px}
.g4{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.g8{grid-template-columns:repeat(auto-fit,minmax(160px,1fr))}
.g2{grid-template-columns:repeat(auto-fit,minmax(420px,1fr))}
.g3{grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
@media (max-width:520px){.g2,.g3{grid-template-columns:1fr}.wrap{padding:8px}.page{padding:10px}}
.card{border:1px solid var(--line);border-radius:6px;padding:12px 14px;display:flex;flex-direction:column;gap:8px;min-width:0}
.card.warn{border-color:#E8C4C0;background:#FDF7F6}
.h{margin:0;font-size:11px;font-weight:600;color:#5B6270;letter-spacing:.06em;text-transform:uppercase}
.warn .h{color:var(--red)}
.note{margin:0;font-size:11px;color:var(--grey);line-height:1.45}
.kpi{border:1px solid var(--line);border-radius:6px;overflow:hidden;min-width:0}
.kpi p{margin:0}
.kpi .kl{padding:6px 10px;background:var(--red);color:#fff;font-size:10px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.kpi .kb{padding:8px 10px;display:flex;flex-direction:column;align-items:center;gap:2px}
.kpi .kv{font-size:22px;font-weight:500;white-space:nowrap;font-variant-numeric:tabular-nums}
.kpi .ks{font-size:11px;text-align:center}
svg{display:block;width:100%;height:auto;font-family:inherit}
svg text{font-size:10px;fill:#6B7280;font-variant-numeric:tabular-nums}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:11px;color:#5B6270}
.sw{display:inline-block;width:10px;height:10px;vertical-align:middle;margin-right:4px}
.scroll{overflow:auto;max-height:560px}
table{border-collapse:collapse;width:100%}
table.wide{min-width:1000px}
th,td{padding:6px 8px;border-bottom:1px solid #ECE8E7;font-size:12px;text-align:left;vertical-align:top}
th{font-size:10px;font-weight:600;color:#3B4252;text-transform:uppercase;letter-spacing:.04em;background:var(--soft);position:sticky;top:0;z-index:1}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.grp td{background:#FBF8F7;font-weight:600}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;background:#EEF0F4;font-size:11px}
.tag.Mess{background:#FBE9E7;color:#7A1414}
.bad{color:var(--red);font-weight:600}.good{color:var(--good);font-weight:600}
.bar{height:9px;background:var(--red);border-radius:0 2px 2px 0}
.bartrack{flex:1;min-width:30px}
.row{display:flex;align-items:center;gap:8px;min-width:0}
.alert{display:flex;justify-content:space-between;gap:8px;font-size:12px;border-bottom:1px solid #F1DEDB;padding:5px 0}
.alert span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.alert b{font-weight:500}
.alert .why{color:var(--red);white-space:nowrap;font-variant-numeric:tabular-nums}
.filters{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
select,.btn{height:34px;padding:0 8px;border:1px solid #D9D4D3;border-radius:6px;background:#fff;font:400 13px inherit;color:var(--ink);cursor:pointer;max-width:100%}
.tbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;padding:12px 16px;background:var(--soft);border:1px solid var(--line);border-left:4px solid var(--red);border-radius:8px}
.tbar p{margin:0}
.tt{display:flex;align-items:center;gap:12px;min-width:0}
svg.ti{width:36px;height:36px;flex:none;padding:8px;border-radius:8px;background:var(--red);fill:none;stroke:#fff;stroke-width:1.8;stroke-linecap:round}
.ts{font-size:12px;color:var(--grey);margin-top:2px}.ts b{color:var(--ink);font-weight:600}
.tbar .tr{display:flex;align-items:flex-end;gap:8px}
.tf{display:flex;flex-direction:column;gap:3px;font-size:10px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#5B6270;min-width:0}
.tf select{height:38px;min-width:150px;padding:0 10px;font-weight:600;font-variant-numeric:tabular-nums}
.tf select:hover,.tf select:focus-visible{border-color:var(--red)}
.ta{height:38px;line-height:36px;color:var(--grey)}
@media (max-width:520px){.tbar .tr{width:100%}.tf{flex:1}.tf select{min-width:0;width:100%}}
.prog{display:flex;flex-direction:column;gap:4px;min-width:0}
.prog .pt{display:flex;justify-content:space-between;gap:8px;font-size:12px}
.prog .pt b{font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
.track{position:relative;height:8px;background:#F1ECEB;border-radius:4px}
.track .fill{position:absolute;left:0;top:0;bottom:0;border-radius:4px}
.track .mk{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink)}
.prog .ps{font-size:11px;color:var(--grey)}
.empty{padding:24px;text-align:center;color:var(--grey);font-size:13px}
.foot{margin:10px 0 0;font-size:11px;color:var(--grey);line-height:1.5}
</style>
</head>
<body>
<div class="wrap">
<div class="top">
  <div><p class="brand">NYNA Coffee · Meta Ads</p><h1 id="title"></h1></div>
  <p class="upd" id="upd"></p>
</div>
<div class="tabs"><button type="button" data-tab="0" class="on">Tổng quan tháng</button><button type="button" data-tab="1">Hằng ngày</button></div>
<div id="p0" class="page"></div>
<div id="p1" class="page" hidden></div>
<p class="foot" id="foot"></p>
</div>
<script type="application/json" id="data">__PAYLOAD__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById('data').textContent);
const RED = '#9E1B1B', INK = '#1F2430', GREY = '#6B7280', GOOD = '#1E7B4F';
const PAGE_COLORS = ['#9E1B1B', '#D9897F', '#BDB5B3', '#5B6270', '#E8C4C0'];
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ok = x => x != null && isFinite(x);
const nf = (x, d) => ok(x) ? x.toLocaleString('vi-VN', {minimumFractionDigits: d || 0, maximumFractionDigits: d || 0}) : '–';
const vnd = x => ok(x) ? nf(Math.round(x)) + 'đ' : '–';
const pc = (x, d) => ok(x) ? nf(x * 100, d === undefined ? 1 : d) + '%' : '–';
const tr = (x, d) => ok(x) ? nf(x / 1e6, d === undefined ? 1 : d) + 'tr' : '–';
const dmy = s => s.slice(8, 10) + '/' + s.slice(5, 7) + '/' + s.slice(0, 4);
const dm = s => s.slice(8, 10) + '/' + s.slice(5, 7);
const TYPES = {}; D.types.forEach(t => { TYPES[t.code] = t; });
const PAGES = {}; D.pages.forEach((p, i) => { PAGES[p.name] = Object.assign({color: PAGE_COLORS[i % PAGE_COLORS.length]}, p); });
const ROWS = D.rows.map(a => ({day: D.days[a[0]], page: D.pages[a[1]].name, plat: D.pages[a[1]].platform, t: a[2],
  post: a[3], g: D.groups[a[4]].name, s: a[5], i: a[6], r: a[7], c: a[8], e: a[9], m: a[10], v: a[11] < 0 ? null : a[11], est: !!a[12], d: a[13] || ''}));
// Tên hiện trên dashboard: "mã ngày | loại | tên bài" (vd 30.11 | TT | NYNA NGUYỄN TRÃI).
const label = c => [c.d, c.t, c.post].filter(Boolean).join(' | ');
const MONTH_DAYS = D.days.filter(d => d >= D.month.first);

function agg(rs) {
  const a = {s: 0, i: 0, c: 0, e: 0, m: 0, v: 0, vk: false, est: false, n: 0};
  for (const r of rs) { a.s += r.s; a.i += r.i; a.c += r.c; a.e += r.e; a.m += r.m; if (r.v != null) { a.v += r.v; a.vk = true; } if (r.est) a.est = true; a.n++; }
  a.cpm = a.i ? a.s / a.i * 1000 : null; a.ctr = a.i ? a.c / a.i * 100 : null; a.cpc = a.c ? a.s / a.c : null;
  a.cpe = a.e ? a.s / a.e : null; a.cpmsg = a.m ? a.s / a.m : null; a.cpv = a.v ? a.s / a.v : null;
  return a;
}
function judge(v, rg, higher) {
  if (!rg || v == null || Number.isNaN(v)) return 'na';
  if (v < rg[0]) return higher ? 'bad' : 'good';
  if (v > rg[1]) return higher ? 'good' : 'bad';
  return 'ok';
}
const JT = {good: 'Tốt', ok: 'Đạt', bad: 'Xấu', na: ''};
const rgTxt = (rg, unit) => rg ? nf(rg[0], rg[0] % 1 ? 1 : 0) + '–' + nf(rg[1], rg[1] % 1 ? 1 : 0) + (unit || 'đ') : '–';
function mainResult(t, a, plat) {
  const T = TYPES[t]; if (!T) return null;
  const fb = D.th.Facebook || {}, ig = D.th.Instagram || {}, th = plat === 'Instagram' ? ig : fb;
  if (T.result === 'tin_nhan') return {label: 'Tin nhắn', short: 'giá TN', count: a.m, cost: a.cpmsg, rg: th.cost_per_message || fb.cost_per_message};
  if (T.result === 'tuong_tac') return {label: 'Tương tác', short: 'giá TT', count: a.e, cost: a.cpe, rg: th.cost_per_engagement || fb.cost_per_engagement};
  if (T.result === 'luot_ig' && a.vk) return {label: 'Lượt truy cập trang IG', short: 'CP/lượt trang', count: a.v, cost: a.cpv, rg: ig.cost_per_ig_visit};
  return {label: 'Click', short: 'CPC', count: a.c, cost: a.cpc, rg: th.cpc || ig.cpc};
}
function campaigns(rs) {
  const m = new Map();
  for (const r of rs) { const k = r.page + '\u0001' + r.d + '\u0001' + r.t + '\u0001' + r.post; if (!m.has(k)) m.set(k, {page: r.page, plat: r.plat, d: r.d, t: r.t, post: r.post, g: r.g, rows: []}); m.get(k).rows.push(r); }
  return [...m.values()].map(c => Object.assign(c, {a: agg(c.rows), reach: c.rows.reduce((x, r) => x + r.r, 0)})).sort((p, q) => q.a.s - p.a.s || (p.post < q.post ? -1 : 1));
}
function alerts(rs) {
  const out = [];
  for (const c of campaigns(rs)) {
    if (c.a.s <= 0) continue;
    const res = mainResult(c.t, c.a, c.plat);
    if (!res || !res.rg) continue;
    if (res.cost == null) out.push({c, why: '0 ' + res.label.toLowerCase(), k: Infinity});
    else if (judge(res.cost, res.rg) === 'bad') out.push({c, why: res.short + ' ' + vnd(res.cost), k: res.cost / res.rg[1]});
  }
  return out.sort((x, y) => y.k - x.k || y.c.a.s - x.c.a.s);
}
const inRange = (from, to) => ROWS.filter(r => r.day >= from && r.day <= to);
function niceScale(max, n) {
  if (!(max > 0)) max = 1;
  const raw = max / (n || 5), p = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(k => k * p).find(s => s >= raw);
  return {step, max: step * Math.ceil(max / step - 1e-9)};
}
const axisLbl = (v, step) => v === 0 ? '0' : (v >= 1e6 ? nf(v / 1e6, step < 1e6 ? 1 : 0) + 'tr' : nf(v));
const kpiTile = (label, value, sub, color, subColor) => '<div class="kpi"><p class="kl">' + esc(label) + '</p><div class="kb"><p class="kv" style="color:' + color + '">' + esc(value) + '</p><p class="ks" style="color:' + (subColor || GREY) + '">' + esc(sub) + '</p></div></div>';
const alertList = (al, max) => al.length ? al.slice(0, max || 12).map(x => '<div class="alert"><span title="' + esc(label(x.c)) + '"><b>' + esc(label(x.c)) + '</b>' + (D.pages.length > 1 ? ' <span style="color:#8A90A0">· ' + esc(PAGES[x.c.page] ? PAGES[x.c.page].label : x.c.page) + '</span>' : '') + '</span><span class="why">' + esc(x.why) + '</span></div>').join('') + (al.length > (max || 12) ? '<p class="note">… và ' + (al.length - (max || 12)) + ' chiến dịch khác</p>' : '') : '<p class="note">Không có chiến dịch ngoài ngưỡng hợp lý.</p>';
function thresholdNote() {
  const fb = D.th.Facebook || {}, ig = D.th.Instagram || {}, parts = [];
  if (fb.cost_per_message) parts.push('giá tin nhắn ' + rgTxt(fb.cost_per_message));
  if (fb.cost_per_engagement) parts.push('giá tương tác ' + rgTxt(fb.cost_per_engagement));
  if (fb.cpm) parts.push('CPM ' + rgTxt(fb.cpm));
  if (fb.ctr) parts.push('CTR ' + rgTxt(fb.ctr, '%'));
  if (fb.cpc) parts.push('CPC ' + rgTxt(fb.cpc));
  const ip = [];
  if (ig.cpm) ip.push('CPM ' + rgTxt(ig.cpm));
  if (ig.ctr) ip.push('CTR ' + rgTxt(ig.ctr, '%'));
  if (ig.cpc) ip.push('CPC ' + rgTxt(ig.cpc));
  if (ig.cost_per_ig_visit) ip.push('CP/lượt trang ' + rgTxt(ig.cost_per_ig_visit));
  return 'Ngưỡng hợp lý (' + (D.th_source === 'sheet' ? 'tab ngưỡng của Marketing' : 'cấu hình') + ') · Facebook: ' + (parts.join(', ') || '–') + ' · Instagram: ' + (ip.join(', ') || '–') + '. Mỗi loại ads chấm theo đúng mục tiêu: TT theo giá tương tác, Mess theo giá tin nhắn, IG theo ' + (TYPES.IG && TYPES.IG.result === 'luot_ig' ? 'chi phí / lượt truy cập trang' : 'CPC') + '.';
}

// ------------------------------------------------------------------ tiến độ tháng
function monthStats(asOf) {
  const rs = inRange(D.month.first, asOf);
  const days = MONTH_DAYS.filter(d => d <= asOf);
  const daily = days.map(d => rs.filter(r => r.day === d).reduce((x, r) => x + r.s, 0));
  const run = Number(asOf.slice(8, 10)), N = D.month.days_in_month;
  const spend = daily.reduce((x, v) => x + v, 0), perDay = run ? spend / run : 0;
  const k = D.kpi || {}, budget = k.budget || null;
  const rev = asOf === D.as_of ? (D.revenue[D.month.key] || null) : null;
  return {rs, days, daily, run, N, spend, perDay, forecast: perDay * N, budget, plan: budget ? Math.round(budget / N) : null,
    rev, adsDT: rev ? spend / rev : null, timeP: run / N, k};
}

// ------------------------------------------------------------------ trang 1: tổng quan tháng
function burnUp(ms, band) {
  const W = 660, H = 260, x0 = 56, x1 = 648, y0 = 222, yT = 18, N = ms.N;
  let c = 0; const cum = ms.daily.map(v => (c += v));
  const top = Math.max(ms.budget || 0, ms.forecast, cum[cum.length - 1] || 0, ms.plan ? ms.plan * N : 0);
  const sc = niceScale(top * 1.05, 5);
  const X = d => x0 + d / N * (x1 - x0), Y = v => y0 - v / sc.max * (y0 - yT);
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Chi tiêu lũy kế so với kế hoạch">';
  if (band) { const a = X(Number(band[0].slice(8, 10)) - 1); s += '<rect x="' + a + '" y="' + yT + '" width="' + (X(Number(band[1].slice(8, 10))) - a) + '" height="' + (y0 - yT) + '" fill="#F7EDEB"/>'; }
  for (let v = 0; v <= sc.max + 1e-6; v += sc.step) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="#EFEAE9"/><text x="' + (x0 - 6) + '" y="' + (Y(v) + 3) + '" text-anchor="end">' + axisLbl(v, sc.step) + '</text>';
  const ticks = [...new Set([1, 5, 10, 15, 20, 25, N])].filter(d => d <= N);
  ticks.forEach(d => { s += '<text x="' + X(d) + '" y="' + (y0 + 16) + '" text-anchor="middle">' + String(d).padStart(2, '0') + '/' + D.month.key.slice(5) + '</text>'; });
  if (ms.budget) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(ms.budget) + '" y2="' + Y(ms.budget) + '" stroke="' + INK + '" stroke-dasharray="2 3"/><text x="' + (x0 + 4) + '" y="' + (Y(ms.budget) - 5) + '" style="fill:' + INK + ';font-size:10.5px">Ngân sách ' + tr(ms.budget, 2) + '</text>';
  if (ms.plan) s += '<path d="M' + X(0) + ' ' + Y(0) + 'L' + X(N) + ' ' + Y(ms.plan * N) + '" fill="none" stroke="#BDB5B3" stroke-width="1.5"/>';
  if (cum.length) {
    const last = cum[cum.length - 1];
    if (ms.run < N) s += '<path d="M' + X(ms.run) + ' ' + Y(last) + 'L' + X(N) + ' ' + Y(ms.forecast) + '" fill="none" stroke="' + RED + '" stroke-width="1.5" stroke-dasharray="5 4"/><text x="' + (X(N) - 4) + '" y="' + (Y(ms.forecast) + 14) + '" text-anchor="end" style="fill:' + RED + ';font-size:10.5px">Dự báo ' + tr(ms.forecast, 2) + '</text>';
    s += '<path d="M' + X(0) + ' ' + Y(0) + cum.map((v, i) => 'L' + X(Number(ms.days[i].slice(8, 10))) + ' ' + Y(v)).join('') + '" fill="none" stroke="' + RED + '" stroke-width="2.5"/>';
    const every = Math.max(2, Math.ceil(cum.length / 5));
    cum.forEach((v, i) => { const x = X(Number(ms.days[i].slice(8, 10))); s += '<circle cx="' + x + '" cy="' + Y(v) + '" r="3" fill="' + RED + '"/>'; if (i % every === 0 && i < cum.length - 1) s += '<text x="' + x + '" y="' + (Y(v) - 8) + '" text-anchor="middle" style="fill:' + RED + ';font-size:9.5px">' + nf(v / 1e6, 2) + '</text>'; });
    s += '<text x="' + (X(ms.run) + 8) + '" y="' + (Y(last) + 4) + '" style="fill:' + RED + ';font-size:11px;font-weight:600">' + tr(last, 2) + '</text>';
  }
  return s + '</svg>';
}
function monthlyBars() {
  const W = 660, H = 260, x0 = 56, x1 = 648, y0 = 222, yT = 22, M = D.months, P = D.pages;
  const fcK = D.month.days_in_month / Number(D.as_of.slice(8, 10));
  let top = 0; M.forEach(m => P.forEach(p => { const v = m.by_page[p.name] || 0; top = Math.max(top, m.current ? v * fcK : v); }));
  const sc = niceScale(top * 1.08, 4), Y = v => y0 - v / sc.max * (y0 - yT);
  const gw = (x1 - x0) / M.length, bw = Math.max(6, Math.min(24, (gw - 14) / P.length - 4));
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Chi phí ads theo tháng và page">';
  for (let v = 0; v <= sc.max + 1e-6; v += sc.step) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="#EFEAE9"/><text x="' + (x0 - 6) + '" y="' + (Y(v) + 3) + '" text-anchor="end">' + axisLbl(v, sc.step) + '</text>';
  M.forEach((m, i) => {
    const gx = x0 + i * gw + (gw - P.length * (bw + 4) + 4) / 2;
    let tot = 0;
    P.forEach((p, j) => {
      const v = m.by_page[p.name] || 0, x = gx + j * (bw + 4), col = PAGES[p.name].color; tot += v;
      if (m.current && v > 0) { const fv = v * fcK; s += '<rect x="' + (x + .75) + '" y="' + Y(fv) + '" width="' + (bw - 1.5) + '" height="' + (y0 - Y(fv)) + '" fill="none" stroke="' + col + '" stroke-width="1.5" stroke-dasharray="3 2"/>'; }
      if (v > 0) s += '<rect x="' + x + '" y="' + Y(v) + '" width="' + bw + '" height="' + (y0 - Y(v)) + '" fill="' + col + '"/><text x="' + (x + bw / 2) + '" y="' + (Y(v) - 3) + '" text-anchor="middle" style="font-size:8.5px;fill:#3B4252">' + nf(v / 1e6, 1) + '</text>';
    });
    s += '<text x="' + (x0 + i * gw + gw / 2) + '" y="' + (y0 + 16) + '" text-anchor="middle" style="fill:' + INK + ';font-size:10.5px;font-weight:500">' + esc(m.label) + ' · ' + tr(tot, 1) + '</text>';
  });
  return s + '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + y0 + '" y2="' + y0 + '" stroke="#BDB5B3"/></svg>';
}
function adsDtLine() {
  const pts = D.months.filter(m => m.ads_dt != null);
  if (!pts.length) return '<p class="empty">' + esc(D.revenue_note || 'Chưa có doanh thu để tính Ads / Doanh thu.') + '</p>';
  const W = 420, H = 270, x0 = 46, x1 = 408, y0 = 222, yT = 24, target = D.kpi && D.kpi.ratio != null ? D.kpi.ratio * 100 : null;
  const vals = pts.map(p => p.ads_dt * 100).concat(target != null ? [target] : []);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = Math.max(.2, (hi - lo) * .25); lo = Math.max(0, lo - pad); hi += pad;
  const sc = niceScale(hi - lo, 5); lo = Math.floor(lo / sc.step) * sc.step; hi = lo + sc.max + sc.step;
  const X = i => pts.length === 1 ? (x0 + x1) / 2 : x0 + 30 + i * (x1 - x0 - 60) / (pts.length - 1), Y = v => y0 - (v - lo) / (hi - lo) * (y0 - yT);
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Ads trên doanh thu theo tháng">';
  for (let v = lo; v <= hi + 1e-6; v += sc.step) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="#EFEAE9"/><text x="' + (x0 - 6) + '" y="' + (Y(v) + 3) + '" text-anchor="end">' + nf(v, 1) + '%</text>';
  if (target != null) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(target) + '" y2="' + Y(target) + '" stroke="' + INK + '" stroke-dasharray="2 3"/><text x="' + (x1 - 2) + '" y="' + (Y(target) + 13) + '" text-anchor="end" style="fill:' + INK + ';font-size:10.5px">Mục tiêu ' + nf(target, 2) + '%</text>';
  s += '<path d="' + pts.map((p, i) => (i ? 'L' : 'M') + X(i) + ' ' + Y(p.ads_dt * 100)).join('') + '" fill="none" stroke="' + RED + '" stroke-width="2"/>';
  pts.forEach((p, i) => { s += '<circle cx="' + X(i) + '" cy="' + Y(p.ads_dt * 100) + '" r="3.5" fill="' + RED + '"/><text x="' + X(i) + '" y="' + (Y(p.ads_dt * 100) - 9) + '" text-anchor="middle" style="fill:' + INK + ';font-size:10.5px;font-weight:600">' + nf(p.ads_dt * 100, 2) + '%</text><text x="' + X(i) + '" y="' + (y0 + 18) + '" text-anchor="middle" style="fill:#3B4252;font-size:10.5px">' + esc(p.label) + (p.current ? '*' : '') + '</text><text x="' + X(i) + '" y="' + (y0 + 32) + '" text-anchor="middle" style="font-size:9.5px">' + nf(1 / p.ads_dt) + 'đ</text>'; });
  return s + '<text x="4" y="' + (y0 + 32) + '" style="font-size:9.5px">DT/1đ ads</text></svg>';
}
function groupBars(rs) {
  const tot = agg(rs), G = D.groups.map(g => ({g, a: agg(rs.filter(r => r.g === g.name))})).filter(x => x.a.n && (x.a.s > 0 || x.a.m > 0 || x.a.e > 0));
  if (!G.length) return '<p class="empty">Chưa có chi tiêu trong kỳ.</p>';
  const mx = k => Math.max(1, ...G.map(x => x.a[k]));
  const cell = (v, max, col, txt) => '<td><div class="row"><div class="bartrack"><div class="bar" style="width:' + (v / max * 100).toFixed(1) + '%;background:' + col + '"></div></div><span class="num">' + txt + '</span></div></td>';
  return '<div class="scroll" style="max-height:none"><table><thead><tr><th>Nhóm</th><th>Chi tiêu</th><th>Tương tác</th><th>Tin nhắn</th></tr></thead><tbody>' +
    G.map(x => '<tr><td style="font-weight:500;white-space:nowrap">' + esc(x.g.name) + '</td>' + cell(x.a.s, mx('s'), RED, vnd(x.a.s) + ' <span style="color:#8A90A0">· ' + pc(tot.s ? x.a.s / tot.s : null) + '</span>') + cell(x.a.e, mx('e'), '#BDB5B3', nf(x.a.e)) + cell(x.a.m, mx('m'), '#D9897F', nf(x.a.m)) + '</tr>').join('') +
    '<tr class="grp"><td>Tổng</td><td class="num">' + vnd(tot.s) + '</td><td class="num">' + nf(tot.e) + '</td><td class="num">' + nf(tot.m) + '</td></tr></tbody></table></div>';
}
// Bộ lọc thời gian của trang tổng quan: từ ngày – đến ngày, tính theo ngày lịch (ngày trống số liệu vẫn đếm).
const ST0 = {from: D.month.first, to: D.as_of};
const CAL_DAYS = Array.from({length: Number(D.as_of.slice(8, 10))}, (_, i) => D.month.key + '-' + String(i + 1).padStart(2, '0'));
const rangeDays = () => CAL_DAYS.filter(d => d >= ST0.from && d <= ST0.to);
function timeCard() {
  const n = rangeDays().length;
  const whole = ST0.from === D.month.first && ST0.to === D.as_of;
  const field = (k, name) => '<label class="tf"><span>' + name + '</span><select data-t="' + k + '">' + CAL_DAYS.map(d => '<option value="' + d + '"' + (d === ST0[k] ? ' selected' : '') + '>' + dmy(d) + '</option>').join('') + '</select></label>';
  const icon = '<svg class="ti" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>';
  return '<div class="tbar"><div class="tt">' + icon + '<div><p class="h">Khoảng thời gian</p><p class="ts"><b>' + n + ' ngày</b> · ' + (whole ? 'lũy kế tháng ' + esc(D.month.label) : 'hai biểu đồ theo tháng giữ nguyên') + '</p></div></div>' +
    '<div class="tr">' + field('from', 'Từ ngày') + '<span class="ta" aria-hidden="true">→</span>' + field('to', 'Đến ngày') + '</div></div>';
}
function rangeTiles(ms, rs, days) {
  const n = days.length, a = agg(rs), perDay = n ? a.s / n : 0, plan = ms.plan ? ms.plan * n : null;
  const mess = agg(rs.filter(r => TYPES[r.t] && TYPES[r.t].result === 'tin_nhan'));
  const over = plan ? a.s / plan - 1 : null;
  return [
    kpiTile('Chi phí ads trong kỳ', tr(a.s, 2), ms.budget ? pc(a.s / ms.budget) + ' ngân sách tháng · ' + n + ' ngày' : n + ' ngày', RED),
    kpiTile('So với kế hoạch kỳ', over == null ? 'Chưa có' : (over >= 0 ? '+' : '−') + pc(Math.abs(over)), plan ? 'Kế hoạch ' + tr(plan, 2) : 'Chưa đặt ngân sách tháng', over > .1 ? RED : INK),
    kpiTile('Ads TB / ngày', vnd(perDay), ms.plan ? 'Kế hoạch ' + vnd(ms.plan) + '/ngày' : 'Chưa có kế hoạch ngày', INK, ms.plan && perDay > ms.plan * 1.1 ? RED : GREY),
    kpiTile('Tin nhắn mới', nf(a.m), mess.cpmsg != null ? 'Giá tin nhắn ' + vnd(mess.cpmsg) : 'Chưa có giá tin nhắn', INK)
  ].join('');
}
function page0() {
  const ms = monthStats(D.as_of), k = ms.k;
  const budgetSub = ms.budget ? pc(ms.spend / ms.budget) + ' ngân sách · ' + pc(ms.timeP) + ' thời gian' : 'Chưa đặt ngân sách tháng · ' + pc(ms.timeP) + ' thời gian';
  const over = ms.budget ? ms.forecast / ms.budget - 1 : null;
  // Ngân sách còn lại + cảnh báo: đã vượt / đang chi nhanh (dự báo vượt) / còn dư theo tốc độ hiện tại.
  const left = ms.budget ? ms.budget - ms.spend : null, daysLeft = ms.N - ms.run;
  const leftSub = left == null ? 'Chưa đặt ngân sách tháng'
    : left < 0 ? 'Đã chi vượt ngân sách ' + tr(-left, 2)
    : over > 0 ? 'Chi quá nhanh: dự báo vượt ' + tr(ms.forecast - ms.budget, 2) + (daysLeft ? ' · nên ≤ ' + vnd(left / daysLeft) + '/ngày' : '')
    : 'Vẫn còn dư: dự báo thừa ' + tr(ms.budget - ms.forecast, 2) + ' cuối tháng';
  const tiles = [
    kpiTile('Ngân sách đã chi tiêu', tr(ms.spend, 2), budgetSub, RED, ms.budget && ms.spend / ms.budget > ms.timeP * 1.1 ? RED : GREY),
    kpiTile('Ngân sách còn lại', left == null ? 'Chưa có' : (left < 0 ? '−' : '') + tr(Math.abs(left), 2), leftSub, left < 0 ? RED : INK, left == null ? GREY : (left < 0 || over > 0 ? RED : GOOD)),
    kpiTile('Ads TB / ngày', vnd(ms.perDay), ms.plan ? 'Kế hoạch ' + vnd(ms.plan) + '/ngày' : 'Chưa có kế hoạch ngày', INK, ms.plan && ms.perDay > ms.plan * 1.1 ? RED : GREY),
    kpiTile('Ads / Doanh thu', ms.adsDT != null ? pc(ms.adsDT, 2) : 'Chưa có', ms.adsDT != null ? (k.ratio != null ? 'Mục tiêu ≤ ' + pc(k.ratio, 2) + ' · 1đ ads → ' + nf(ms.rev / ms.spend) + 'đ DT' : '1đ ads → ' + nf(ms.rev / ms.spend) + 'đ DT') : (D.revenue_note || 'Chưa có doanh thu'), ms.adsDT == null ? GREY : (k.ratio != null && ms.adsDT > k.ratio ? RED : GOOD), GREY)
  ].join('');
  const legendP = D.pages.map(p => '<span><span class="sw" style="background:' + PAGES[p.name].color + '"></span>' + esc(p.label) + '</span>').join('');
  const whole = ST0.from === D.month.first && ST0.to === D.as_of;
  const rs = whole ? ms.rs : inRange(ST0.from, ST0.to), span = dm(ST0.from) + ' – ' + dm(ST0.to);
  const al = alerts(whole ? ROWS.filter(r => r.day === D.as_of) : rs);
  return timeCard() + '<section class="grid g4">' + (whole ? tiles : rangeTiles(ms, rs, rangeDays())) + '</section>' +
    '<div class="grid g2"><div class="card"><p class="h">Chi tiêu lũy kế tháng ' + esc(D.month.label) + ' so với kế hoạch (triệu đồng)</p>' + burnUp(ms, whole ? null : [ST0.from, ST0.to]) +
    '<div class="legend"><span><span class="sw" style="height:3px;width:14px;background:' + RED + '"></span>Thực tế lũy kế</span>' + (ms.plan ? '<span><span class="sw" style="height:2px;width:14px;background:#BDB5B3"></span>Kế hoạch ' + vnd(ms.plan) + '/ngày</span>' : '') + '<span style="color:' + RED + '">- - Dự báo theo tốc độ hiện tại</span></div></div>' +
    '<div class="card"><p class="h">Chi phí ads theo tháng và page · ' + D.months.length + ' tháng gần nhất (triệu đồng)</p>' + monthlyBars() +
    '<div class="legend">' + legendP + '<span><span class="sw" style="border:1.5px dashed ' + RED + ';background:none"></span>Dự báo ' + esc(D.month.short) + '</span><span>· cạnh tên tháng = tổng</span></div></div></div>' +
    '<div class="grid g3"><div class="card"><p class="h">Ads / Doanh thu theo tháng</p>' + adsDtLine() + (D.months.some(m => m.current && m.ads_dt != null) ? '<p class="note">* tháng đang chạy: lũy kế đến ' + dm(D.as_of) + '. Doanh thu toàn chuỗi (gồm VAT) từ iPOS.</p>' : '') + '</div>' +
    '<div class="card"><p class="h">Nhóm nội dung · ' + (whole ? 'lũy kế tháng (01–' + dm(D.as_of) + ')' : span) + '</p>' + groupBars(rs) + '</div>' +
    '<div class="card warn"><p class="h">Chiến dịch ngoài ngưỡng hợp lý · ' + (whole ? dm(D.as_of) : span) + '</p>' + alertList(al, 10) + '<p class="note" style="margin-top:auto">' + esc(thresholdNote()) + '</p></div></div>';
}

// ------------------------------------------------------------------ trang 2: hằng ngày
const ST = {day: D.as_of, page: 'all', loai: 'all', nhom: 'all'};
const match = r => (ST.page === 'all' || r.page === ST.page) && (ST.loai === 'all' || r.t === ST.loai) && (ST.nhom === 'all' || r.g === ST.nhom);
const prevDay = d => { const i = D.days.indexOf(d); return i > 0 ? D.days[i - 1] : null; };
function delta(cur, prev, higherGood) {
  if (!prev) return {t: 'Không có số hôm trước', c: GREY};
  const ch = (cur - prev) / prev;
  if (Math.abs(ch) < .0005) return {t: '≈ hôm trước', c: GREY};
  const up = ch > 0;
  return {t: (up ? '▲ ' : '▼ ') + pc(Math.abs(ch)) + ' so với ' + dm(prevDay(ST.day)), c: higherGood == null ? GREY : (up === higherGood ? GOOD : RED)};
}
function judgedTile(label, v, txt, rg, higher, unit) {
  const j = judge(v, rg, higher);
  return kpiTile(label, txt, rg ? (JT[j] ? JT[j] + ' · ' : '') + 'ngưỡng ' + rgTxt(rg, unit) : '', INK, j === 'bad' ? RED : j === 'good' ? GOOD : GREY);
}
function dayBars(title, vals, labels, fmt, sel) {
  const W = 420, H = 170, x0 = 40, x1 = 412, y0 = 140, yT = 18, n = vals.length;
  const sc = niceScale(Math.max(...vals, 0) * 1.1, 4), Y = v => y0 - v / sc.max * (y0 - yT);
  const gw = (x1 - x0) / Math.max(1, n), bw = Math.min(34, gw - 10);
  let s = '<div class="card"><p class="h">' + esc(title) + '</p><svg viewBox="0 0 ' + W + ' ' + H + '">';
  for (let v = 0; v <= sc.max + 1e-6; v += sc.step) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + Y(v) + '" y2="' + Y(v) + '" stroke="#EFEAE9"/><text x="' + (x0 - 6) + '" y="' + (Y(v) + 3) + '" text-anchor="end">' + axisLbl(v, sc.step) + '</text>';
  vals.forEach((v, i) => { const x = x0 + i * gw + (gw - bw) / 2; s += '<rect x="' + x + '" y="' + Y(v) + '" width="' + bw + '" height="' + (y0 - Y(v)) + '" fill="' + (labels[i] === sel ? RED : '#E8C4C0') + '"/><text x="' + (x + bw / 2) + '" y="' + (Y(v) - 4) + '" text-anchor="middle" style="fill:#3B4252;font-size:9.5px">' + fmt(v) + '</text><text x="' + (x + bw / 2) + '" y="' + (y0 + 14) + '" text-anchor="middle">' + dm(labels[i]) + '</text>'; });
  return s + '</svg></div>';
}
function typeTable(rs, tot) {
  const codes = D.types.map(t => t.code).concat([...new Set(rs.map(r => r.t))].filter(t => !TYPES[t]));
  const body = codes.map(code => {
    const sub = rs.filter(r => r.t === code); if (!sub.length) return '';
    const a = agg(sub); if (!(a.s > 0 || a.m > 0 || a.e > 0)) return '';
    const plat = sub.every(r => r.plat === 'Instagram') ? 'Instagram' : 'Facebook', res = mainResult(code, a, plat);
    if (!res) return '<tr><td><span class="tag">' + esc(code || '?') + '</span> · chưa khai báo (không chấm)</td><td class="num">' + vnd(a.s) + '</td><td class="num">' + pc(tot.s ? a.s / tot.s : null) + '</td><td class="num">–</td><td class="num">–</td><td class="num">–</td></tr>';
    const j = res.cost == null ? (a.s > 0 && res.rg ? 'bad' : 'na') : judge(res.cost, res.rg);
    return '<tr><td><span class="tag ' + esc(code) + '">' + esc(code) + '</span> · ' + esc(res.label) + '</td><td class="num">' + vnd(a.s) + '</td><td class="num">' + pc(tot.s ? a.s / tot.s : null) + '</td><td class="num">' + nf(res.count) + '</td><td class="num ' + j + '">' + vnd(res.cost) + '</td><td class="num">' + rgTxt(res.rg) + '</td></tr>';
  }).join('');
  return '<div class="card"><p class="h">Hiệu quả theo loại ads · theo đúng mục tiêu</p><div class="scroll"><table><thead><tr><th>Loại · kết quả chính</th><th class="num">Chi tiêu</th><th class="num">% chi</th><th class="num">Kết quả</th><th class="num">CP / KQ</th><th class="num">Ngưỡng</th></tr></thead><tbody>' + (body || '<tr><td colspan="6" class="empty">Không có dữ liệu.</td></tr>') + '</tbody></table></div></div>';
}
function campaignTable(rs, tot) {
  const fb = D.th.Facebook || {}, ig = D.th.Instagram || {};
  const cls = j => j === 'bad' ? 'bad' : j === 'good' ? 'good' : '';
  const groups = D.groups.map(g => ({g, cs: campaigns(rs.filter(r => r.g === g.name)).filter(c => c.a.s > 0)})).filter(x => x.cs.length);
  let n = 0;
  const body = groups.map(({g, cs}) => {
    const gr = rs.filter(r => r.g === g.name), a = agg(gr); n += cs.length;
    const aT = agg(gr.filter(r => TYPES[r.t] && TYPES[r.t].result === 'tuong_tac')), aM = agg(gr.filter(r => TYPES[r.t] && TYPES[r.t].result === 'tin_nhan'));
    const head = '<tr class="grp"><td colspan="2">' + esc(g.name) + ' <span style="font-weight:400;color:#8A90A0">· ' + cs.length + ' chiến dịch' + (g.rev ? ' · DT: ' + esc(g.rev) : '') + (g.kpi ? ' · KPI ' + tr(g.kpi, 0) : '') + '</span></td><td class="num">' + vnd(a.s) + '</td><td class="num">' + pc(tot.s ? a.s / tot.s : null) + '</td><td class="num">' + nf(a.e) + '</td><td class="num">' + vnd(aT.cpe) + '</td><td class="num">' + nf(a.m) + '</td><td class="num">' + vnd(aM.cpmsg) + '</td><td class="num">' + vnd(a.cpm) + '</td><td class="num">' + (a.ctr != null ? nf(a.ctr, 2) + '%' : '–') + '</td><td class="num">' + vnd(a.cpc) + '</td><td class="num"></td></tr>';
    return head + cs.map(c => {
      const T = TYPES[c.t], R = c.plat === 'Instagram' ? ig : fb, isMsg = T && T.result === 'tin_nhan';
      const jE = T && T.result === 'tuong_tac' ? judge(c.a.e ? c.a.cpe : Infinity, R.cost_per_engagement || fb.cost_per_engagement) : 'na';
      const jM = isMsg ? judge(c.a.m ? c.a.cpmsg : Infinity, R.cost_per_message || fb.cost_per_message) : 'na';
      const sec = T && !isMsg;
      const jCpm = sec ? judge(c.a.cpm, R.cpm) : 'na', jCtr = sec ? judge(c.a.ctr, R.ctr, true) : 'na', jCpc = sec && c.a.c ? judge(c.a.cpc, R.cpc) : 'na';
      const fq = c.rows.length === 1 && c.reach ? nf(c.a.i / c.reach, 2) : '–';
      return '<tr><td>' + esc(label(c)) + (D.pages.length > 1 && ST.page === 'all' ? ' <span style="color:#8A90A0">· ' + esc(PAGES[c.page] ? PAGES[c.page].label : c.page) + '</span>' : '') + '</td><td><span class="tag ' + esc(c.t) + '">' + esc(c.t || '?') + '</span></td><td class="num">' + vnd(c.a.s) + '</td><td class="num"></td><td class="num">' + nf(c.a.e) + '</td><td class="num ' + cls(jE) + '">' + vnd(c.a.cpe) + '</td><td class="num">' + (c.a.m ? nf(c.a.m) : '–') + '</td><td class="num ' + cls(jM) + '">' + vnd(c.a.cpmsg) + '</td><td class="num ' + cls(jCpm) + '">' + vnd(c.a.cpm) + '</td><td class="num ' + cls(jCtr) + '">' + (c.a.ctr != null ? nf(c.a.ctr, 2) + '%' : '–') + '</td><td class="num ' + cls(jCpc) + '">' + vnd(c.a.cpc) + (c.a.est ? '*' : '') + '</td><td class="num">' + fq + '</td></tr>';
    }).join('');
  }).join('');
  return '<div class="card"><p class="h">Chi tiêu theo nhóm nội dung &amp; chiến dịch</p><p class="note">' + n + ' chiến dịch có chi tiêu · <span class="bad">đỏ</span> = xấu hơn ngưỡng · <span class="good">xanh</span> = tốt hơn ngưỡng · ads Mess chỉ chấm giá tin nhắn · dòng nhóm: CP / TT tính trên ads TT, CP / TN trên ads Mess · * click ước tính = chi tiêu ÷ CPC</p><div class="scroll"><table class="wide"><thead><tr><th>Nhóm / chiến dịch</th><th>Loại</th><th class="num">Chi tiêu</th><th class="num">% chi</th><th class="num">Tương tác</th><th class="num">CP / TT</th><th class="num">Tin nhắn</th><th class="num">CP / TN</th><th class="num">CPM</th><th class="num">CTR</th><th class="num">CPC</th><th class="num">Tần suất</th></tr></thead><tbody>' + (body || '<tr><td colspan="12" class="empty">Không có chiến dịch có chi tiêu.</td></tr>') + '</tbody></table></div></div>';
}
function progress(asOf) {
  const ms = monthStats(asOf), k = ms.k, mk = (ms.timeP * 100).toFixed(1) + '%';
  const item = (label, main, w, marker, sub, color) => '<div class="prog"><div class="pt"><span>' + esc(label) + '</span><b style="color:' + color + '">' + esc(main) + '</b></div><div class="track"><div class="fill" style="width:' + Math.max(0, Math.min(100, w)).toFixed(1) + '%;background:' + color + '"></div>' + (marker ? '<div class="mk" style="left:' + marker + '"></div>' : '') + '</div><span class="ps">' + esc(sub) + '</span></div>';
  const rS = ms.budget ? ms.spend / ms.budget : null, dDay = ms.plan ? ms.perDay / ms.plan - 1 : null;
  const revKpi = k.revenue_kpi || null, rR = ms.rev && revKpi ? ms.rev / revKpi : null;
  const items = [
    item('Tổng chi phí ads', vnd(ms.spend), rS != null ? rS * 100 : 0, rS != null ? mk : null, rS != null ? pc(rS) + ' ngân sách ' + vnd(ms.budget) : 'Chưa đặt ngân sách tháng', rS != null && rS > ms.timeP * 1.1 ? RED : INK),
    item('Ads TB / ngày', vnd(ms.perDay), ms.plan ? ms.perDay / ms.plan * 50 : 0, ms.plan ? '50%' : null, ms.plan ? 'Kế hoạch ' + vnd(ms.plan) + '/ngày · ' + (dDay >= 0 ? 'cao hơn ' : 'thấp hơn ') + pc(Math.abs(dDay)) : 'Chưa có kế hoạch', dDay > .1 ? RED : INK),
    item('Doanh thu toàn chuỗi', ms.rev ? (rR != null ? pc(rR) + ' KPI' : vnd(ms.rev)) : 'Chưa có', rR != null ? rR * 100 : 0, rR != null ? mk : null, ms.rev ? vnd(ms.rev) + (revKpi ? ' / KPI ' + vnd(revKpi) : '') : (asOf !== D.as_of ? 'Chỉ có ở ngày ' + dm(D.as_of) : (D.revenue_note || 'Chưa có doanh thu')), rR == null ? GREY : (rR >= ms.timeP ? GOOD : RED)),
    item('Ads / Doanh thu', ms.adsDT != null ? pc(ms.adsDT, 2) : 'Chưa có', ms.adsDT != null && k.ratio ? ms.adsDT / k.ratio * 50 : 0, k.ratio ? '50%' : null, (k.ratio != null ? 'Mục tiêu ≤ ' + pc(k.ratio, 2) : 'Chưa đặt mục tiêu') + (ms.adsDT != null ? ' · 1đ ads → ' + nf(ms.rev / ms.spend) + 'đ DT' : ''), ms.adsDT == null ? GREY : (k.ratio != null && ms.adsDT > k.ratio ? RED : GOOD))
  ].join('');
  return '<section class="card"><div class="pt" style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px"><p class="h">Lũy kế tháng ' + esc(D.month.label) + ' · 01–' + dm(asOf) + ' · toàn tài khoản</p><span class="note">Số ngày đã chạy ' + ms.run + ' / ' + ms.N + ' · ' + pc(ms.timeP) + ' thời gian (vạch đen)</span></div><div class="grid g4">' + items + '</div></section>';
}
function page1() {
  const day = ST.day, pd = prevDay(day), rs = ROWS.filter(r => r.day === day && match(r)), prs = pd ? ROWS.filter(r => r.day === pd && match(r)) : null;
  const T = agg(rs), P = prs && prs.length ? agg(prs) : null, fb = D.th.Facebook || {};
  const mess = agg(rs.filter(r => TYPES[r.t] && TYPES[r.t].result === 'tin_nhan')), tt = agg(rs.filter(r => TYPES[r.t] && TYPES[r.t].result === 'tuong_tac'));
  const filtered = ST.page !== 'all' || ST.loai !== 'all' || ST.nhom !== 'all';
  const opt = (v, t, cur) => '<option value="' + esc(v) + '"' + (v === cur ? ' selected' : '') + '>' + esc(t) + '</option>';
  const dS = delta(T.s, P && P.s, null), dM = delta(T.m, P && P.m, true), dE = delta(T.e, P && P.e, true);
  const tiles = [
    kpiTile('Chi tiêu', vnd(T.s), dS.t, RED, dS.c),
    judgedTile('CPM', T.cpm, vnd(T.cpm), fb.cpm), judgedTile('CPC', T.cpc, vnd(T.cpc) + (T.est ? '*' : ''), fb.cpc),
    judgedTile('CTR', T.ctr, T.ctr != null ? nf(T.ctr, 2) + '%' : '–', fb.ctr, true, '%'),
    kpiTile('Tin nhắn mới', nf(T.m), dM.t, INK, dM.c), judgedTile('Giá tin nhắn · Mess', mess.cpmsg, vnd(mess.cpmsg), fb.cost_per_message),
    kpiTile('Tương tác', nf(T.e), dE.t, INK, dE.c), judgedTile('Giá tương tác · TT', tt.cpe, vnd(tt.cpe), fb.cost_per_engagement)
  ].join('');
  const idx = D.days.indexOf(day), last7 = D.days.slice(Math.max(0, idx - 6), idx + 1);
  const sp = last7.map(d => ROWS.filter(r => r.day === d && match(r)).reduce((x, r) => x + r.s, 0));
  const msg = last7.map(d => ROWS.filter(r => r.day === d && match(r)).reduce((x, r) => x + r.m, 0));
  const plat = {}; rs.forEach(r => { plat[r.plat] = (plat[r.plat] || 0) + r.s; });
  const platHtml = Object.keys(plat).sort((a, b) => plat[b] - plat[a]).map(k => '<div class="row" style="font-size:12px"><span style="width:76px">' + esc(k) + '</span><div class="bartrack"><div class="bar" style="width:' + (T.s ? plat[k] / T.s * 100 : 0).toFixed(1) + '%"></div></div><span class="num">' + vnd(plat[k]) + ' · ' + pc(T.s ? plat[k] / T.s : null) + '</span></div>').join('') || '<p class="note">Không có chi tiêu.</p>';
  const scopeTxt = filtered ? 'đang lọc: ' + [ST.page !== 'all' ? (PAGES[ST.page] ? PAGES[ST.page].label : ST.page) : '', ST.loai !== 'all' ? 'loại ' + ST.loai : '', ST.nhom !== 'all' ? ST.nhom : ''].filter(Boolean).join(' · ') : 'toàn tài khoản';
  return '<div class="filters">' +
    '<select data-k="day" aria-label="Ngày">' + MONTH_DAYS.slice().reverse().map(d => opt(d, dmy(d), day)).join('') + '</select>' +
    '<select data-k="page" aria-label="Page">' + opt('all', 'Page: Tất cả', ST.page) + D.pages.map(p => opt(p.name, p.label + ' (' + p.name + ')', ST.page)).join('') + '</select>' +
    '<select data-k="loai" aria-label="Loại ads">' + opt('all', 'Loại ads: Tất cả', ST.loai) + D.types.map(t => opt(t.code, t.code + ' – ' + t.label, ST.loai)).join('') + '</select>' +
    '<select data-k="nhom" aria-label="Nhóm nội dung">' + opt('all', 'Nhóm nội dung: Tất cả', ST.nhom) + D.groups.map(g => opt(g.name, g.name, ST.nhom)).join('') + '</select>' +
    (filtered ? '<button type="button" class="btn" data-reset="1">Xoá lọc</button>' : '') +
    '<span class="note">Ngày ' + dmy(day) + (pd ? ' · so với ' + dm(pd) : '') + ' · ' + esc(scopeTxt) + '</span></div>' +
    '<section class="grid g8">' + tiles + '</section>' + progress(day) +
    '<div class="grid g3">' + dayBars('Chi tiêu theo ngày (đ) · ' + scopeTxt, sp, last7, v => nf(v / 1e6, 2) + 'tr', day) + dayBars('Tin nhắn theo ngày · ' + scopeTxt, msg, last7, v => nf(v), day) + typeTable(rs, T) + '</div>' +
    campaignTable(rs, T) +
    '<div class="grid g2"><div class="card"><p class="h">Tỉ trọng chi tiêu theo nền tảng</p>' + platHtml + '</div>' +
    '<div class="card warn"><p class="h">Cảnh báo · chiến dịch ngoài ngưỡng hợp lý · ' + dm(day) + '</p>' + alertList(alerts(rs), 15) + '<p class="note">' + esc(thresholdNote()) + '</p></div></div>';
}

// ------------------------------------------------------------------ khung
function draw0() {
  const host = document.getElementById('p0');
  host.innerHTML = page0();
  host.querySelectorAll('select[data-t]').forEach(el => el.addEventListener('change', () => {
    ST0[el.dataset.t] = el.value;
    if (ST0.from > ST0.to) ST0[el.dataset.t === 'from' ? 'to' : 'from'] = el.value;
    draw0();
  }));
}
function draw1() {
  const host = document.getElementById('p1');
  host.innerHTML = page1();
  host.querySelectorAll('select[data-k]').forEach(el => el.addEventListener('change', e => { ST[el.dataset.k] = e.target.value; draw1(); }));
  const rb = host.querySelector('[data-reset]'); if (rb) rb.addEventListener('click', () => { ST.page = ST.loai = ST.nhom = 'all'; draw1(); });
}
document.getElementById('title').innerHTML = 'Chi phí Ads · tháng ' + esc(D.month.label) + ' <small>· lũy kế 01–' + dm(D.as_of) + ' · ' + Number(D.as_of.slice(8, 10)) + '/' + D.month.days_in_month + ' ngày</small>';
document.getElementById('upd').textContent = 'Số liệu đến ' + dmy(D.as_of) + (D.read_at ? ' · đọc sheet lúc ' + D.read_at : '') + ' · tạo lúc ' + D.generated;
document.getElementById('foot').textContent = [D.fee_note, D.warnings.length ? 'Lưu ý dữ liệu sheet: ' + D.warnings.join('; ') : '', 'Link hết hạn lúc ' + D.expires + '.'].filter(Boolean).join(' ');
if (!ROWS.length) {
  document.getElementById('p0').innerHTML = '<p class="empty">Chưa có số liệu ads trong tháng ' + esc(D.month.label) + '.</p>';
  document.getElementById('p1').innerHTML = '<p class="empty">Chưa có số liệu ads.</p>';
} else {
  draw0();
  draw1();
}
document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b));
  document.getElementById('p0').hidden = b.dataset.tab !== '0';
  document.getElementById('p1').hidden = b.dataset.tab !== '1';
}));
</script>
</body>
</html>
"""


def render_ads_html(payload: dict) -> str:
    return TEMPLATE.replace("__PAYLOAD__", embed_json(payload), 1)
