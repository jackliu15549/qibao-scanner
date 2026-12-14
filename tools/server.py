# -*- coding: utf-8 -*-
"""本地回测看板服务器 — localhost:8765
汇总所有回测结论，Three.js 3D 可视化 + Chart.js 2D 图表
"""
import json
import math
import sys
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
DAILY = ROOT / "data" / "daily"

# ========== 读取所有 parquet → JSON ==========
import pandas as pd

def pq_to_json(name):
    f = RESULTS / name
    if not f.exists():
        return []
    df = pd.read_parquet(f)
    return df.to_dict(orient="records")

data = {
    "platform_breakout": pq_to_json("platform_breakout.parquet"),
    "popular_theories": pq_to_json("popular_theories.parquet"),
    "winner_profiles": pq_to_json("winner_profiles.parquet"),
    "robustness_w10": pq_to_json("robustness_w10.parquet"),
    "oversold_check": pq_to_json("oversold_check.parquet"),
    "signal_families": pq_to_json("signal_families.parquet"),
}

# 加载每轮完整交易记录（按轮次分组，用于API按需返回）
SIM_DIR = ROOT / "ai炒股模拟迭代测试"
sim_file = SIM_DIR / "dashboard_data.json"
if sim_file.exists():
    with open(sim_file, "r", encoding="utf-8") as f:
        data["simulation"] = json.load(f)
else:
    data["simulation"] = None

# 预加载交易数据到内存（API按需返回）
import pandas as pd
_sim_trades_cache = {}
_trades_csv = SIM_DIR / "all_trades.csv"
if _trades_csv.exists():
    _trades_df = pd.read_csv(_trades_csv, dtype=str, keep_default_na=False)
    for _rid, _grp in _trades_df.groupby("round_id"):
        _sim_trades_cache[int(_rid)] = _grp.to_dict(orient="records")

# ========== HTML 模板 ==========
HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>A股量化回测看板</title>
<script src="https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
:root {
  --bg: #0a0e17; --card: #131825; --border: #1e2a3a;
  --text: #e0e6ed; --muted: #6b7a8f; --accent: #00d4aa;
  --red: #ff4757; --green: #00d4aa; --gold: #ffd700;
  --blue: #4a9eff; --purple: #a855f7;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
  background: var(--bg); color: var(--text);
  font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif;
  min-height: 100vh; padding: 20px;
}
.container { max-width: 1400px; margin: 0 auto; }
header {
  text-align: center; padding: 30px 0 20px;
  border-bottom: 1px solid var(--border); margin-bottom: 30px;
}
header h1 {
  font-size: 28px; font-weight: 700;
  background: linear-gradient(135deg, var(--accent), var(--blue));
  -webkit-background-clip: text; -webkit-text-fill-color: transparent;
}
header p { color: var(--muted); margin-top: 8px; font-size: 14px; }
.grid { display: grid; gap: 20px; }
.grid-2 { grid-template-columns: 1fr 1fr; }
.grid-3 { grid-template-columns: 1fr 1fr 1fr; }
@media (max-width: 900px) { .grid-2, .grid-3 { grid-template-columns: 1fr; } }
.card {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; padding: 20px; position: relative;
  overflow: hidden;
}
.card::before {
  content: ''; position: absolute; top: 0; left: 0; right: 0; height: 2px;
  background: linear-gradient(90deg, transparent, var(--accent), transparent);
}
.card h2 { font-size: 16px; margin-bottom: 16px; color: var(--accent); }
.card h3 { font-size: 13px; color: var(--muted); margin: 12px 0 8px; }
.stat { display: flex; justify-content: space-between; align-items: center;
  padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,0.05); }
.stat:last-child { border: none; }
.stat-label { color: var(--muted); font-size: 13px; }
.stat-value { font-weight: 600; font-size: 15px; }
.pos { color: var(--green); } .neg { color: var(--red); }
.neu { color: var(--gold); }
canvas { max-width: 100%; }
.chart-wrap { position: relative; height: 280px; }
.chart-wrap-3d { height: 400px; }
.tag {
  display: inline-block; padding: 2px 10px; border-radius: 4px;
  font-size: 11px; font-weight: 600; margin-right: 6px;
}
.tag-pass { background: rgba(0,212,170,0.15); color: var(--green); }
.tag-fail { background: rgba(255,71,87,0.15); color: var(--red); }
.tag-warn { background: rgba(255,215,0,0.15); color: var(--gold); }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: left; color: var(--muted); padding: 8px 6px;
  border-bottom: 1px solid var(--border); font-weight: 500; }
td { padding: 8px 6px; border-bottom: 1px solid rgba(255,255,255,0.03); }
tr:hover { background: rgba(255,255,255,0.02); }
.section { margin-bottom: 30px; }
.conclusion {
  background: linear-gradient(135deg, rgba(0,212,170,0.08), rgba(74,158,255,0.08));
  border: 1px solid var(--border); border-radius: 12px; padding: 24px;
}
.conclusion h2 { color: var(--accent); margin-bottom: 16px; }
.conclusion ul { list-style: none; padding: 0; }
.conclusion li { padding: 8px 0 8px 24px; position: relative; line-height: 1.6; }
.conclusion li::before { content: '▸'; position: absolute; left: 0; color: var(--accent); }
.funnel { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.funnel-step { background: var(--card); border: 1px solid var(--border);
  border-radius: 8px; padding: 12px 20px; text-align: center; min-width: 120px; }
.funnel-step .num { font-size: 24px; font-weight: 700; color: var(--accent); }
.funnel-step .label { font-size: 11px; color: var(--muted); margin-top: 4px; }
.funnel-arrow { color: var(--muted); font-size: 20px; }
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>A股量化回测看板</h1>
    <p>3212 只主板股票 · 5 年日线 · 含退市股 · 2021-2026 · localhost:8765</p>
  </header>

  <!-- 漏斗 -->
  <div class="section">
    <div class="card">
      <h2>数据漏斗</h2>
      <div class="funnel">
        <div class="funnel-step"><div class="num">45,418</div><div class="label">权威首板事件</div></div>
        <div class="funnel-arrow">→</div>
        <div class="funnel-step"><div class="num">3,352</div><div class="label">龙头候选</div></div>
        <div class="funnel-arrow">→</div>
        <div class="funnel-step"><div class="num">2,602</div><div class="label">大牛股(60日+50%)</div></div>
        <div class="funnel-arrow">→</div>
        <div class="funnel-step"><div class="num">197</div><div class="label">平台破位信号</div></div>
      </div>
    </div>
  </div>

  <!-- 平台破位 3D -->
  <div class="section">
    <div class="card">
      <h2>平台破位参数网格 — 3D 收益曲面</h2>
      <p style="color:var(--muted);font-size:13px;margin-bottom:12px">
        X=量比阈值 · Y=价格带宽 · Z=持有3日平均收益% · 颜色=胜率</p>
      <div class="chart-wrap-3d" id="three-container"></div>
    </div>
  </div>

  <div class="grid grid-2">
    <!-- 平台破位表格 -->
    <div class="card">
      <h2>平台破位网格明细（持有3日）</h2>
      <div id="pb-table"></div>
    </div>

    <!-- 民间理论 -->
    <div class="card">
      <h2>民间炒股理论验证（持有3日）</h2>
      <div class="chart-wrap" style="height:320px"><canvas id="theories-chart"></canvas></div>
      <div id="theories-table" style="margin-top:12px"></div>
    </div>
  </div>

  <div class="grid grid-2">
    <!-- 大牛股雷达图 -->
    <div class="card">
      <h2>大牛股启动前特征 vs 随机对照</h2>
      <div class="chart-wrap" style="height:300px"><canvas id="radar-chart"></canvas></div>
      <div id="winner-stats" style="margin-top:12px"></div>
    </div>

    <!-- 信号族对比 -->
    <div class="card">
      <h2>三信号族 + 超跌首阳 对比</h2>
      <div class="chart-wrap" style="height:300px"><canvas id="family-chart"></canvas></div>
      <div id="family-table" style="margin-top:12px"></div>
    </div>
  </div>

  <!-- 结论 -->
  <div class="section">
    <div class="conclusion">
      <h2>核心结论</h2>
      <ul>
        <li><b>平台破位（弹簧蓄力）</b>是唯一统计显著的信号族：8组参数全为正，最优格 p=0.029，bootstrap CI 不含0。但收益右偏（去顶10%转负），靠少数大肉单。</li>
        <li><b>大牛股不是从安静启动的</b>：83% 启动前20天已有涨停（平均3.4次），96% MACD在零轴上方，87%均线多头排列——是"已经在跑的火"，不是"弹簧蓄力"。</li>
        <li><b>民间理论大多不如随机买</b>：缠论三买、老鸭头、MACD金叉、KDJ超卖金叉全部不跑赢基线（+0.29%）。唯独"超跌首阳"统计显著（+0.95%，p<0.001）但边缘薄且2026年衰减至+0.04%。</li>
        <li><b>追涨最伤</b>：均线多头排列+突破新高 = -0.74%，连板动量 = -0.67%。完美形态往往是高位接盘。</li>
        <li><b>实操建议</b>：小仓位试"平台破位"或"超跌首阳"，接受右偏分布，做好止损；不可重仓单票。</li>
      </ul>
    </div>
  </div>
</div>

<script>
const DATA = __DATA__;

// ========== 平台破位表格 ==========
(function() {
  const rows = DATA.platform_breakout.filter(r => r.hold === 3)
    .sort((a,b) => b.avg - a.avg);
  let html = '<table><tr><th>变体</th><th>n</th><th>胜率</th><th>平均</th><th>中位</th><th>盈亏比</th><th>去顶5笔</th></tr>';
  rows.forEach(r => {
    const name = r.family.replace('平台破位(vc=','vc=').replace(',bd=',' bd=').replace(',w=',' w=').replace(',m=',' m=');
    html += `<tr><td>${name}</td><td>${r.n}</td>
      <td>${(r.win*100).toFixed(1)}%</td>
      <td class="${(r.avg*100>=0?'pos':'neg')}">${(r.avg*100).toFixed(2)}%</td>
      <td class="${(r.med*100>=0?'pos':'neg')}">${(r.med*100).toFixed(2)}%</td>
      <td>${r.plr.toFixed(2)}</td>
      <td class="${(r.avg_trim5*100>=0?'pos':'neg')}">${(r.avg_trim5*100).toFixed(2)}%</td></tr>`;
  });
  html += '</table>';
  document.getElementById('pb-table').innerHTML = html;
})();

// ========== 民间理论图表 ==========
(function() {
  const rows = DATA.popular_theories.filter(r => r.h3_n > 0)
    .sort((a,b) => b.h3_avg - a.h3_avg);
  const labels = rows.map(r => r.theory);
  const avgs = rows.map(r => +(r.h3_avg*100).toFixed(2));
  const colors = avgs.map(v => v >= 0.29 ? '#00d4aa' : '#ff4757');
  new Chart(document.getElementById('theories-chart'), {
    type: 'bar',
    data: { labels, datasets: [{ data: avgs, backgroundColor: colors, borderRadius: 4 }] },
    options: {
      indexAxis: 'y', responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: '#1e2a3a' }, ticks: { color: '#6b7a8f' } },
        y: { grid: { display: false }, ticks: { color: '#e0e6ed', font: { size: 11 } } }
      }
    }
  });
  let html = '<table><tr><th>理论</th><th>n</th><th>平均</th><th>胜率</th><th>逐年正</th><th>最差年</th></tr>';
  rows.forEach(r => {
    html += `<tr><td>${r.theory}</td><td>${r.h3_n}</td>
      <td class="${(r.h3_avg*100>=0?'pos':'neg')}">${(r.h3_avg*100).toFixed(2)}%</td>
      <td>${(r.h3_win*100).toFixed(1)}%</td>
      <td>${r.h3_yr_pos}/${r.h3_yr_n}</td>
      <td class="neg">${(r.h3_worst_yr*100).toFixed(2)}%</td></tr>`;
  });
  html += `<tr style="border-top:2px solid var(--border)"><td><b>随机基线</b></td><td>2000</td>
    <td class="pos"><b>+0.29%</b></td><td>48.4%</td><td>-</td><td>-</td></tr>`;
  html += '</table>';
  document.getElementById('theories-table').innerHTML = html;
})();

// ========== 大牛股雷达图 ==========
(function() {
  const w = DATA.winner_profiles.filter(r => r.group === 'winner');
  const rnd = DATA.winner_profiles.filter(r => r.group === 'random');
  const metrics = [
    { label: '有涨停比例', w: (w.filter(r=>r.limit_count_pre20>0).length/w.length*100), r: (rnd.filter(r=>r.limit_count_pre20>0).length/rnd.length*100) },
    { label: 'MACD零上', w: (w.filter(r=>r.dif_position==='above_zero').length/w.length*100), r: (rnd.filter(r=>r.dif_position==='above_zero').length/rnd.length*100) },
    { label: '多头排列', w: (w.filter(r=>r.ma_align==='bullish').length/w.length*100), r: (rnd.filter(r=>r.ma_align==='bullish').length/rnd.length*100) },
    { label: 'KDJ超买', w: (w.filter(r=>r.kdj_state==='overbought').length/w.length*100), r: (rnd.filter(r=>r.kdj_state==='overbought').length/rnd.length*100) },
    { label: '量能放大', w: (w.filter(r=>r.vol_trend==='expanding').length/w.length*100), r: (rnd.filter(r=>r.vol_trend==='expanding').length/rnd.length*100) },
    { label: '贴近新高', w: (w.filter(r=>r.drawdown_from_hi>-0.05).length/w.length*100), r: (rnd.filter(r=>r.drawdown_from_hi>-0.05).length/rnd.length*100) },
  ];
  new Chart(document.getElementById('radar-chart'), {
    type: 'radar',
    data: {
      labels: metrics.map(m => m.label),
      datasets: [
        { label: '大牛股', data: metrics.map(m => m.w),
          borderColor: '#00d4aa', backgroundColor: 'rgba(0,212,170,0.15)', pointBackgroundColor: '#00d4aa' },
        { label: '随机对照', data: metrics.map(m => m.r),
          borderColor: '#ff4757', backgroundColor: 'rgba(255,71,87,0.15)', pointBackgroundColor: '#ff4757' }
      ]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      scales: { r: { min: 0, max: 100, grid: { color: '#1e2a3a' },
        angleLines: { color: '#1e2a3a' }, pointLabels: { color: '#e0e6ed', font: { size: 11 } },
        ticks: { color: '#6b7a8f', backdropColor: 'transparent' } } },
      plugins: { legend: { position: 'bottom', labels: { color: '#e0e6ed' } } }
    }
  });
  let html = '';
  metrics.forEach(m => {
    html += `<div class="stat"><span class="stat-label">${m.label}</span>
      <span><span class="pos">${m.w.toFixed(0)}%</span> vs <span class="neg">${m.r.toFixed(0)}%</span></span></div>`;
  });
  document.getElementById('winner-stats').innerHTML = html;
})();

// ========== 信号族对比 ==========
(function() {
  const pf = DATA.platform_breakout.filter(r => r.hold === 3 && r.family.includes('w=10'));
  const of = DATA.oversold_check.filter(r => r.hold === 3);
  const sf = DATA.signal_families.filter(r => r.family === '弱转强' && r.hold === 3);
  const cf = DATA.signal_families.filter(r => r.family === '连板动量' && r.hold === 3);
  const labels = ['平台破位(w=10)', '超跌首阳', '弱转强', '连板动量', '随机基线'];
  const avgs = [pf[0]?.avg*100 || 0, of[0]?.avg*100 || 0, sf[0]?.avg*100 || 0, cf[0]?.avg*100 || 0, 0.29];
  const ns = [pf[0]?.n || 0, of[0]?.n || 0, sf[0]?.n || 0, cf[0]?.n || 0, 2000];
  const colors = avgs.map(v => v >= 0 ? '#00d4aa' : '#ff4757');
  new Chart(document.getElementById('family-chart'), {
    type: 'bar',
    data: { labels, datasets: [{ data: avgs, backgroundColor: colors, borderRadius: 6 }] },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { color: '#e0e6ed', font: { size: 11 } } },
        y: { grid: { color: '#1e2a3a' }, ticks: { color: '#6b7a8f', callback: v => v + '%' } }
      }
    }
  });
  let html = '<table><tr><th>信号族</th><th>n</th><th>平均</th><th>胜率</th><th>p值</th></tr>';
  const rows = [
    ['平台破位(w=10)', pf[0]], ['超跌首阳', of[0]], ['弱转强', sf[0]], ['连板动量', cf[0]]
  ];
  rows.forEach(([name, r]) => {
    if (!r) return;
    const p = r.p !== undefined ? (r.p < 0.001 ? '<0.001' : r.p.toFixed(4)) : '-';
    html += `<tr><td>${name}</td><td>${r.n}</td>
      <td class="${(r.avg*100>=0?'pos':'neg')}">${(r.avg*100).toFixed(2)}%</td>
      <td>${(r.win*100).toFixed(1)}%</td><td>${p}</td></tr>`;
  });
  html += `<tr style="border-top:2px solid var(--border)"><td><b>随机基线</b></td><td>2000</td>
    <td class="pos"><b>+0.29%</b></td><td>48.4%</td><td>-</td></tr>`;
  html += '</table>';
  document.getElementById('family-table').innerHTML = html;
})();

// ========== Three.js 3D 曲面 ==========
(function() {
  const container = document.getElementById('three-container');
  const w = container.clientWidth, h = 400;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0a0e17);
  const camera = new THREE.PerspectiveCamera(50, w/h, 0.1, 1000);
  camera.position.set(8, 8, 8); camera.lookAt(0, 0, 0);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(w, h); container.appendChild(renderer.domElement);

  // 网格数据
  const rows = DATA.platform_breakout.filter(r => r.hold === 3);
  const grid = {};
  rows.forEach(r => {
    const m = r.family.match(/vc=([\d.]+).*bd=([\d.]+).*w=(\d+).*m=(\d+)/);
    if (m) grid[`${m[1]}_${m[2]}`] = r;
  });
  const volCaps = [0.7, 0.8, 0.9];
  const bands = [0.10, 0.12, 0.14];
  const geo = new THREE.PlaneGeometry(6, 6, volCaps.length-1, bands.length-1);
  const positions = geo.attributes.position;
  const colors = [];
  for (let i = 0; i < positions.count; i++) {
    const x = positions.getX(i), y = positions.getY(i);
    const vi = Math.round((x + 3) / 3 * (volCaps.length-1));
    const bi = Math.round((y + 3) / 3 * (bands.length-1));
    if (vi < 0 || vi >= volCaps.length || bi < 0 || bi >= bands.length) continue;
    const key = `${volCaps[vi]}_${bands[bi]}`;
    const r = grid[key];
    if (r) {
      const z = r.avg * 100 * 1.5; // 放大Z
      positions.setZ(i, z);
      const win = r.win;
      colors.push(0, win, 1-win); // 绿→红
    } else {
      positions.setZ(i, 0);
      colors.push(0.1, 0.1, 0.15);
    }
  }
  geo.computeVertexNormals();
  const mat = new THREE.MeshPhongMaterial({
    vertexColors: true, side: THREE.DoubleSide, shininess: 60,
    transparent: true, opacity: 0.85
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.rotation.x = -Math.PI / 2;
  scene.add(mesh);

  // 线框
  const wire = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({
    color: 0x1e2a3a, wireframe: true, transparent: true, opacity: 0.3
  }));
  wire.rotation.x = -Math.PI / 2; scene.add(wire);

  // 坐标
  const axes = new THREE.AxesHelper(4); scene.add(axes);

  // 灯光
  scene.add(new THREE.AmbientLight(0x404060, 1.5));
  const dl = new THREE.DirectionalLight(0xffffff, 1); dl.position.set(5,10,5); scene.add(dl);

  // 标签
  const makeLabel = (text, x, y, z) => {
    const c = document.createElement('canvas'); c.width = 128; c.height = 32;
    const ctx = c.getContext('2d');
    ctx.fillStyle = '#6b7a8f'; ctx.font = '12px sans-serif'; ctx.fillText(text, 4, 20);
    const tex = new THREE.CanvasTexture(c);
    const spr = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true }));
    spr.position.set(x, y, z); spr.scale.set(1.5, 0.4, 1);
    scene.add(spr);
  };
  makeLabel('量比→', 3.5, -3.2, 0);
  makeLabel('带宽↑', -3.5, 3.5, 0);
  makeLabel('收益%', 0, 0, 4);

  // 鼠标交互
  let isDrag = false, px = 0, py = 0, rx = 0, ry = 0;
  renderer.domElement.addEventListener('mousedown', e => { isDrag = true; px = e.clientX; py = e.clientY; });
  renderer.domElement.addEventListener('mouseup', () => isDrag = false);
  renderer.domElement.addEventListener('mousemove', e => {
    if (!isDrag) return;
    ry += (e.clientX - px) * 0.01; rx += (e.clientY - py) * 0.01;
    px = e.clientX; py = e.clientY;
  });
  renderer.domElement.addEventListener('wheel', e => {
    camera.position.multiplyScalar(1 + e.deltaY * 0.001);
  });

  function animate() {
    requestAnimationFrame(animate);
    mesh.rotation.z = ry; wire.rotation.z = ry;
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
  }
  animate();
})();

// ========== 模拟交易结果 ==========
(function() {
  const sim = DATA.simulation;
  if (!sim) return;
  const summary = sim.summary;
  const rounds = sim.rounds;

  const conclusion = document.querySelector('.conclusion');
  const simDiv = document.createElement('div');
  simDiv.className = 'section';
  simDiv.innerHTML = `
    <div class="card">
      <h2>AI 模拟炒股 — 100轮迭代测试</h2>
      <div style="display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:16px">
        <div style="text-align:center;padding:12px;background:rgba(0,212,170,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--green)">${summary.avg_return >= 0 ? '+' : ''}${summary.avg_return}%</div>
          <div style="font-size:11px;color:var(--muted)">平均收益</div>
        </div>
        <div style="text-align:center;padding:12px;background:rgba(0,212,170,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--green)">${summary.median_return >= 0 ? '+' : ''}${summary.median_return}%</div>
          <div style="font-size:11px;color:var(--muted)">中位收益</div>
        </div>
        <div style="text-align:center;padding:12px;background:rgba(0,212,170,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--green)">${summary.best_return >= 0 ? '+' : ''}${summary.best_return}%</div>
          <div style="font-size:11px;color:var(--muted)">最佳轮次</div>
        </div>
        <div style="text-align:center;padding:12px;background:rgba(255,71,87,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--red)">${summary.worst_return >= 0 ? '+' : ''}${summary.worst_return}%</div>
          <div style="font-size:11px;color:var(--muted)">最差轮次</div>
        </div>
        <div style="text-align:center;padding:12px;background:rgba(0,212,170,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--green)">${summary.profitable_rounds}/100</div>
          <div style="font-size:11px;color:var(--muted)">盈利轮次</div>
        </div>
        <div style="text-align:center;padding:12px;background:rgba(255,215,0,0.08);border-radius:8px">
          <div style="font-size:28px;font-weight:700;color:var(--gold)">${summary.best_strategy}</div>
          <div style="font-size:11px;color:var(--muted)">最佳策略</div>
        </div>
      </div>
      <div class="chart-wrap" style="height:220px"><canvas id="sim-chart"></canvas></div>
      <div style="margin-top:8px;font-size:13px;color:var(--muted)">
        最佳参数: 止盈${(summary.best_params.take_profit*100).toFixed(0)}% / 止损${(summary.best_params.stop_loss*100).toFixed(0)}% / 最长${summary.best_params.max_hold}日 / 最大持仓${summary.best_params.max_positions}只 / 单仓${summary.best_params.pos_size*100}% / T+0=${summary.best_params.t0}
      </div>
    </div>

    <div class="card" style="margin-top:20px">
      <h2>100轮详细操作记录（点击展开每轮买卖流水）</h2>
      <div id="rounds-detail"></div>
    </div>
  `;
  conclusion.parentNode.insertBefore(simDiv, conclusion);

  // 收益曲线
  new Chart(document.getElementById('sim-chart'), {
    type: 'line',
    data: {
      labels: rounds.map((r,i) => `R${r.round_id}`),
      datasets: [{
        label: '每轮收益率%',
        data: rounds.map(r => r.return_pct),
        borderColor: '#00d4aa', backgroundColor: 'rgba(0,212,170,0.1)',
        fill: true, pointRadius: 2, pointHoverRadius: 5, borderWidth: 2
      }]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: '#1e2a3a' }, ticks: { color: '#6b7a8f', font: { size: 9 } } },
        y: { grid: { color: '#1e2a3a' }, ticks: { color: '#6b7a8f', callback: v => v + '%' } }
      }
    }
  });

  // 每轮详情表
  const container = document.getElementById('rounds-detail');
  let html = '<table><tr><th>轮次</th><th>策略</th><th>起始日</th><th>收益</th><th>终值</th><th>买入</th><th>卖出</th><th>胜率</th><th>最大回撤</th><th>操作</th></tr>';
  rounds.forEach(r => {
    const retClass = r.return_pct >= 0 ? 'pos' : 'neg';
    html += `<tr style="cursor:pointer" onclick="toggleRound(${r.round_id})">
      <td><b>R${r.round_id}</b></td>
      <td>${r.strategy}</td>
      <td style="font-size:11px">${r.start_date}</td>
      <td class="${retClass}"><b>${r.return_pct >= 0 ? '+' : ''}${r.return_pct}%</b></td>
      <td>${r.final_value.toLocaleString()}</td>
      <td>${r.n_buys}</td>
      <td>${r.n_sells}</td>
      <td>${(r.win_rate*100).toFixed(0)}%</td>
      <td class="neg">${r.max_drawdown.toFixed(1)}%</td>
      <td><button onclick="event.stopPropagation();toggleRound(${r.round_id})" 
        style="background:var(--border);color:var(--text);border:none;padding:4px 12px;
        border-radius:4px;cursor:pointer;font-size:11px">展开</button></td>
    </tr>
    <tr id="round-detail-${r.round_id}" style="display:none">
      <td colspan="10" style="padding:0">
        <div id="round-trades-${r.round_id}" style="padding:8px 16px;background:rgba(0,0,0,0.2)"></div>
      </td>
    </tr>`;
  });
  html += '</table>';
  container.innerHTML = html;

  window.toggleRound = async function(rid) {
    const row = document.getElementById('round-detail-' + rid);
    const btn = row.previousElementSibling.querySelector('button');
    if (row.style.display === 'none') {
      row.style.display = '';
      btn.textContent = '收起';
      const div = document.getElementById('round-trades-' + rid);
      div.innerHTML = '<span style="color:var(--muted)">加载中...</span>';
      try {
        const resp = await fetch(`/api/trades/${rid}`);
        const trades = await resp.json();
        if (trades.length === 0) {
          div.innerHTML = '<span style="color:var(--muted)">无交易记录</span>';
          return;
        }
        let th = '<table style="font-size:11px"><tr><th>日期</th><th>代码</th><th>方向</th><th>价格</th><th>股数</th><th>金额</th><th>盈亏</th><th>收益率</th><th>持仓天数</th><th>原因</th></tr>';
        trades.forEach(t => {
          const isBuy = t.action === 'BUY';
          const profit = t.profit != null ? (t.profit >= 0 ? '+' : '') + Number(t.profit).toFixed(0) : '-';
          const ret = t.return_pct != null ? (t.return_pct >= 0 ? '+' : '') + Number(t.return_pct).toFixed(2) + '%' : '-';
          const actionColor = isBuy ? 'var(--blue)' : 'var(--green)';
          th += `<tr>
            <td>${t.date}</td>
            <td><b>${t.code6}</b></td>
            <td style="color:${actionColor};font-weight:600">${isBuy ? '买入' : '卖出'}</td>
            <td>${t.price}</td>
            <td>${t.shares}</td>
            <td>${(t.cost || t.proceeds || 0).toLocaleString()}</td>
            <td class="${t.profit >= 0 ? 'pos' : 'neg'}">${profit}</td>
            <td class="${t.return_pct >= 0 ? 'pos' : 'neg'}">${ret}</td>
            <td>${t.hold_days || '-'}</td>
            <td style="font-size:10px;color:var(--muted)">${t.reason}</td>
          </tr>`;
        });
        th += '</table>';
        div.innerHTML = th;
      } catch(e) {
        div.innerHTML = '<span style="color:var(--red)">加载失败</span>';
      }
    } else {
      row.style.display = 'none';
      btn.textContent = '展开';
    }
  };
})();
</script>
</body>
</html>
"""

# ========== HTTP Handler ==========
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/index.html":
            html = HTML.replace("__DATA__", json.dumps(
                {k: v for k, v in data.items() if k != "sim_trades_by_round"},
                ensure_ascii=False, default=str))
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        elif parsed.path == "/api/qibao":
            # 起爆器扫描结果 JSON（供 App 拉取）
            import json as _json
            qibao_file = ROOT / "results" / "qibao_scanner.json"
            if qibao_file.exists():
                with open(qibao_file, "r", encoding="utf-8") as f:
                    body = _json.dumps(_json.load(f), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "qibao_scanner.json not found. Run qibao_scanner.py first.")
        elif parsed.path.startswith("/api/trades/"):
            try:
                rid = int(parsed.path.split("/")[-1])
                trades = _sim_trades_cache.get(rid, [])
                # Convert numeric string fields back to numbers, None for empty
                for t in trades:
                    for k, v in t.items():
                        if v == "" or v == "nan" or v == "NaN":
                            t[k] = None
                        elif k in ("price", "cost", "proceeds", "profit", "cash_after", "return_pct", "round_id", "hold_days", "shares"):
                            try:
                                t[k] = float(v) if "." in v else int(v)
                            except (ValueError, TypeError):
                                pass
                body = json.dumps(trades, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ValueError, Exception):
                self.send_error(400)
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        pass  # 静默日志

if __name__ == "__main__":
    port = 8765
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"看板已启动: http://0.0.0.0:{port}")
    print(f"局域网访问: http://<本机IP>:{port}")
    print(f"起爆器App接口: http://<本机IP>:{port}/api/qibao")
    print("按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
        server.shutdown()
