#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Borameter 复刻恐慌综合指数注入 VIX 期货快照页面（幂等）。

用法：
    python inject_borameter.py path/to/vixfutures.html        # 原地注入
    python inject_borameter.py input.html -o output.html      # 另存
    python inject_borameter.py --print-core                   # 打印核心 JS（供 Node 验证）

远程接入：在 update_node.py 生成 HTML 写盘之后调用本文件的 inject_borameter(html)，
把返回值写回即可。指数由页面 JS 从当天 SNAPSHOT 实时计算，数据一更新指数自动更新。

复刻口径：Osachoff「百分位对齐 + 等权合成」，5/13 分量，21 日窗口相对分位。
非 VTS 官方读数，官方精确权重未公开。
"""

from __future__ import annotations

import argparse
from pathlib import Path

MARK = "BORAMETER_INJECTED"

CSS = r"""
/* BORAMETER_INJECTED */
.borameter-badge {
  display: inline-flex; align-items: center; gap: 9px;
  background: #fff; border: 1px solid #e2e8f0; border-radius: 10px;
  padding: 4px 10px; box-shadow: var(--shadow); min-width: 168px;
}
.bor-gauge { width: 58px; height: 36px; flex: 0 0 58px; }
.bor-info { display: flex; flex-direction: column; line-height: 1.25; }
.bor-title { font-size: 10px; color: var(--muted); font-weight: 700; letter-spacing: .3px; }
.bor-title em { font-style: normal; color: #94a3b8; font-weight: 500; }
.bor-num { font-size: 22px; font-weight: 800; letter-spacing: -.8px; color: #1d4ed8; }
.bor-num small { font-size: 11px; font-weight: 600; color: var(--faint); }
.bor-state { font-size: 10.5px; color: var(--muted); white-space: nowrap; }
@media (max-width: 720px) {
  .borameter-badge { min-width: 148px; }
  .bor-gauge { width: 48px; flex-basis: 48px; }
}
"""

BADGE_HTML = r"""
        <!-- BORAMETER_INJECTED -->
        <div id="borameterBadge" class="borameter-badge" title="Borameter 复刻指数：5 分量等权百分位合成，窗口内相对分位；非 VTS 官方读数">
          <svg class="bor-gauge" viewBox="0 0 100 58" aria-hidden="true">
            <path d="M 12 50 A 38 38 0 0 1 19.26 27.66" fill="none" stroke="#16a34a" stroke-width="9"/>
            <path d="M 19.26 27.66 A 38 38 0 0 1 68.31 16.70" fill="none" stroke="#60a5fa" stroke-width="9"/>
            <path d="M 68.31 16.70 A 38 38 0 0 1 83.86 32.75" fill="none" stroke="#f59e0b" stroke-width="9"/>
            <path d="M 83.86 32.75 A 38 38 0 0 1 88 50" fill="none" stroke="#dc2626" stroke-width="9"/>
            <circle id="borDot" cx="12" cy="50" r="3.4" fill="#fff" stroke="#6b4fbb" stroke-width="1.8"/>
            <g id="borNeedle"><polygon points="12,50 52.4,48.4 47.6,51.6" fill="#6b4fbb"/></g>
          </svg>
          <div class="bor-info">
            <span class="bor-title">Borameter <em>复刻</em></span>
            <span class="bor-num"><span id="borValue">--</span><small>/100</small></span>
            <span id="borState" class="bor-state">计算中…</span>
          </div>
        </div>
"""

# 核心计算：纯函数，不碰 DOM，便于 Node 直接验证。
JS_CORE = r"""
function computeBorameter(snapshot) {
  function pctRank(val, series) {
    var n = series.length, below = 0, equal = 0;
    for (var i = 0; i < n; i++) {
      var x = series[i];
      if (typeof x !== 'number' || !isFinite(x)) continue;
      if (x < val) below++;
      else if (x === val) equal++;
    }
    return n ? (below + 0.5 * equal) / n * 100 : 50;
  }
  var dates = snapshot && snapshot.dates || [];
  var curves = snapshot && snapshot.curves || {};
  var recs = [];
  for (var i = 0; i < dates.length; i++) {
    var c = curves[dates[i]];
    if (!c || !c.ok || !c.metrics || !c.spot || typeof c.spot.price !== 'number') continue;
    var m = c.metrics;
    if (typeof m.front !== 'number' || typeof m.second !== 'number' ||
        typeof m.back !== 'number' || typeof m.frontSecondSpreadPct !== 'number' ||
        typeof m.frontBackSpreadPct !== 'number') continue;
    recs.push({
      label: c.date,
      spot: c.spot.price,
      basis: c.spot.price - m.front,
      m1: m.front,
      c12: m.frontSecondSpreadPct,
      c1b: m.frontBackSpreadPct
    });
  }
  if (!recs.length) return null;
  function col(key) { return recs.map(function (r) { return r[key]; }); }
  var spots = col('spot'), bases = col('basis'), m1s = col('m1'),
      c12s = col('c12'), c1bs = col('c1b');
  function scoreOf(r) {
    var comps = [
      pctRank(r.spot, spots),
      pctRank(r.basis, bases),
      pctRank(r.m1, m1s),
      100 - pctRank(r.c12, c12s),
      100 - pctRank(r.c1b, c1bs)
    ];
    return comps.reduce(function (a, b) { return a + b; }, 0) / comps.length;
  }
  var cur = recs[0];
  return {
    score: scoreOf(cur),
    label: cur.label,
    n: recs.length,
    comps: [pctRank(cur.spot, spots), pctRank(cur.basis, bases), pctRank(cur.m1, m1s),
            100 - pctRank(cur.c12, c12s), 100 - pctRank(cur.c1b, c1bs)]
  };
}
"""

JS_DOM = r"""
(function () {
  try {
    if (typeof SNAPSHOT === 'undefined') return;
    var r = computeBorameter(SNAPSHOT);
    if (!r) return;
    var v = r.score;
    var el = document.getElementById('borValue');
    if (!el) return;
    el.textContent = v.toFixed(1);
    var band, color;
    if (v < 20)       { band = '极度平静 · 现金'; color = '#15803d'; }
    else if (v < 66)  { band = '中性偏稳 · 股票'; color = '#1d4ed8'; }
    else if (v < 85)  { band = '警戒 · 避险'; color = '#b45309'; }
    else              { band = '危机 · 多波动率'; color = '#b91c1c'; }
    var st = document.getElementById('borState');
    if (st) { st.textContent = band; st.style.color = color; }
    el.style.color = color;
    var deg = v * 1.8;
    var needle = document.getElementById('borNeedle');
    if (needle) needle.setAttribute('transform', 'rotate(' + deg.toFixed(2) + ' 50 50)');
    var theta = (180 - deg) * Math.PI / 180;
    var dot = document.getElementById('borDot');
    if (dot) {
      dot.setAttribute('cx', (50 + 38 * Math.cos(theta)).toFixed(2));
      dot.setAttribute('cy', (50 - 38 * Math.sin(theta)).toFixed(2));
    }
    var badge = document.getElementById('borameterBadge');
    if (badge) {
      badge.title = 'Borameter 复刻读数 ' + v.toFixed(1) + '（结算 ' + r.label +
        '，' + r.n + ' 日窗口，5 分量等权百分位）\n' +
        '现货/基差/M1/展期/远月：' +
        r.comps.map(function (x) { return x.toFixed(1); }).join(' / ') +
        '\n非 VTS 官方读数';
    }
  } catch (e) {
    var v0 = document.getElementById('borValue');
    if (v0) v0.textContent = '—';
    var s0 = document.getElementById('borState');
    if (s0) s0.textContent = '计算失败';
    if (window.console) console.warn('Borameter compute failed:', e);
  }
})();
"""

JS_BLOCK = "\n  <script>\n/* BORAMETER_INJECTED */\n" + JS_CORE + "\n" + JS_DOM + "\n  </script>\n"


def inject_borameter(html: str) -> str:
    """幂等注入：已注入则原样返回，保证远程每天重复执行不产生重复元素。"""
    if MARK in html:
        return html

    if "</style>" not in html:
        raise ValueError("找不到 </style>，无法注入 Borameter 样式")
    html = html.replace("</style>", CSS + "\n  </style>", 1)

    if '<div class="top-actions">' in html:
        html = html.replace('<div class="top-actions">',
                            '<div class="top-actions">' + BADGE_HTML, 1)
    elif "<header" in html:
        i = html.find(">")
        html = html[: i + 1] + BADGE_HTML + html[i + 1 :]
    else:
        raise ValueError("找不到 top-actions / header，无法注入右上角徽章")

    if "</body>" not in html:
        raise ValueError("找不到 </body>，无法注入 Borameter 脚本")
    html = html.replace("</body>", JS_BLOCK + "</body>", 1)
    return html


def main() -> int:
    ap = argparse.ArgumentParser(description="注入 Borameter 指数到 VIX 期货页面")
    ap.add_argument("html", nargs="?", help="待注入的 HTML 文件")
    ap.add_argument("-o", "--output", help="输出文件，默认原地写回")
    ap.add_argument("--print-core", action="store_true", help="打印核心 JS 供 Node 验证")
    args = ap.parse_args()

    if args.print_core:
        print(JS_CORE)
        return 0
    if not args.html:
        ap.error("需要指定 HTML 文件（或用 --print-core）")

    p = Path(args.html)
    html = p.read_text(encoding="utf-8")
    out = inject_borameter(html)
    target = Path(args.output) if args.output else p
    target.write_text(out, encoding="utf-8")
    print(f"[OK] {'already injected' if MARK in html else 'injected'} -> {target} ({len(out)} chars)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
