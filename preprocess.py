"""
preprocess.py – PeMS08_FV 数据预处理 + 单文件 HTML 生成器

【用户配置区】修改下方两行后重新运行: python preprocess.py
"""

import json
import math
import os
from datetime import date, timedelta
import pandas as pd

# ── 用户配置：修改此处后重新运行 python preprocess.py ──────────────────────
DATE_START = "2016-07-01"   # 含，格式 YYYY-MM-DD，数据最早 2016-07-01
DATE_END   = "2016-07-07"   # 含，格式 YYYY-MM-DD，数据最晚 2016-08-31
# ──────────────────────────────────────────────────────────────────────────────

# ── 路径常量 ────────────────────────────────────────────────────────────────
BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
DATA_DIR  = os.path.join(BASE_DIR, "..", "PeMS08_FV")
OUT_HTML  = os.path.join(BASE_DIR, "index.html")

GEO_FILE  = os.path.join(DATA_DIR, "PeMS08_FV.geo")
REL_FILE  = os.path.join(DATA_DIR, "PeMS08_FV.rel")
DYNA_FILE = os.path.join(DATA_DIR, "PeMS08_FV.dyna")

TIMESTEPS        = 288   # 24h × 12 per hour
INTERVAL_MINUTES = 5


# ── 1. 读取拓扑 ──────────────────────────────────────────────────────────────
def load_topology():
    geo = pd.read_csv(GEO_FILE)
    nodes = sorted(geo["geo_id"].astype(int).tolist())
    node_list = [{"id": n} for n in nodes]

    rel = pd.read_csv(REL_FILE)
    link_list = [
        {
            "source": int(r["origin_id"]),
            "target": int(r["destination_id"]),
            "cost":   float(r["cost"]),
        }
        for _, r in rel.iterrows()
    ]
    return {"nodes": node_list, "links": link_list}


# ── 2. 读取时序（多日） ───────────────────────────────────────────────────────
def build_dates(start: str, end: str) -> list[str]:
    d0 = date.fromisoformat(start)
    d1 = date.fromisoformat(end)
    result = []
    cur = d0
    while cur <= d1:
        result.append(cur.isoformat())
        cur += timedelta(days=1)
    return result


def load_timeseries(node_ids: list[int], dates: list[str]) -> dict:
    # 288 个时间标签（仅 HH:MM，与日期无关）
    timestamps = []
    for i in range(TIMESTEPS):
        minutes = i * INTERVAL_MINUTES
        hh, mm = divmod(minutes, 60)
        timestamps.append(f"{hh:02d}:{mm:02d}")

    dates_set = set(dates)

    # 初始化：data[date_str][entity_id] = {flow, occupancy, speed}
    data = {}
    for d in dates:
        data[d] = {
            str(n): {
                "flow":      [None] * TIMESTEPS,
                "occupancy": [None] * TIMESTEPS,
                "speed":     [None] * TIMESTEPS,
            }
            for n in node_ids
        }

    max_flow = 0.0

    chunks = pd.read_csv(
        DYNA_FILE,
        usecols=["time", "entity_id", "traffic_flow",
                 "traffic_occupancy", "traffic_speed"],
        chunksize=50_000,
    )

    for chunk in chunks:
        # 按日期字符串前缀筛选（快速剔除范围外行）
        chunk_dates = chunk["time"].str[:10]
        mask = chunk_dates.isin(dates_set)
        sub = chunk[mask]
        if sub.empty:
            continue
        sub = sub.copy()
        sub["date_key"] = sub["time"].str[:10]
        sub["step_idx"] = (
            sub["time"].str[11:13].astype(int) * 60
            + sub["time"].str[14:16].astype(int)
        ) // INTERVAL_MINUTES

        for row in sub.itertuples(index=False):
            step = row.step_idx
            if step < 0 or step >= TIMESTEPS:
                continue
            d_key = row.date_key
            eid   = str(int(row.entity_id))
            if eid not in data.get(d_key, {}):
                continue

            flow  = None if (isinstance(row.traffic_flow,        float) and math.isnan(row.traffic_flow))        else float(row.traffic_flow)
            occ   = None if (isinstance(row.traffic_occupancy,   float) and math.isnan(row.traffic_occupancy))   else float(row.traffic_occupancy)
            speed = None if (isinstance(row.traffic_speed,       float) and math.isnan(row.traffic_speed))       else float(row.traffic_speed)

            data[d_key][eid]["flow"][step]      = flow
            data[d_key][eid]["occupancy"][step] = occ
            data[d_key][eid]["speed"][step]     = speed

            if flow is not None and flow > max_flow:
                max_flow = flow

    return {
        "dates":      dates,
        "timestamps": timestamps,
        "data":       data,
        "meta": {
            "timesteps":        TIMESTEPS,
            "interval_minutes": INTERVAL_MINUTES,
            "maxFlow":          max_flow,
        },
    }


# ── 3. HTML 模板 ─────────────────────────────────────────────────────────────
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>PeMS08_FV 交通状态可视化</title>
<script src="https://cdn.jsdelivr.net/npm/d3@7/dist/d3.min.js"></script>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{display:flex;flex-direction:column;height:100vh;background:#0d1117;color:#e6edf3;font-family:'Segoe UI',sans-serif;font-size:13px}

/* 顶栏 */
#topbar{display:flex;align-items:center;gap:16px;padding:8px 16px;background:#161b22;border-bottom:1px solid #30363d;flex-shrink:0}
#topbar h1{font-size:15px;font-weight:600;white-space:nowrap}
#legend{display:flex;align-items:center;gap:6px;margin-left:8px}
.legend-bar{width:120px;height:10px;border-radius:4px;background:linear-gradient(to right,#ff4444,#ffcc00,#44cc44)}
.legend-label{font-size:11px;color:#8b949e}
#date-sel{background:#21262d;border:1px solid #30363d;color:#e6edf3;border-radius:6px;padding:3px 8px;font-size:13px;cursor:pointer;margin-left:auto}
#date-sel:focus{outline:none;border-color:#1f6feb}
#cur-time{font-size:13px;color:#8b949e;white-space:nowrap}

/* 主区 */
#main{display:flex;flex:1;overflow:hidden}
#svg-wrap{flex:1;position:relative;overflow:hidden}
#graph-svg{width:100%;height:100%}

/* 右侧面板 */
#panel{width:220px;background:#161b22;border-left:1px solid #30363d;display:flex;flex-direction:column;padding:12px;gap:10px;flex-shrink:0;overflow-y:auto}
#panel h2{font-size:13px;color:#8b949e;border-bottom:1px solid #30363d;padding-bottom:6px}
#node-id{font-size:18px;font-weight:700;color:#58a6ff}
.metric-row{display:flex;justify-content:space-between;align-items:baseline}
.metric-label{color:#8b949e;font-size:11px}
.metric-val{font-size:14px;font-weight:600}
#mini-speed-wrap,#mini-flow-wrap{margin-top:4px}
.mini-title{font-size:11px;color:#8b949e;margin-bottom:2px}
svg.mini{display:block;width:100%}

/* 底部控制 */
#controls{background:#161b22;border-top:1px solid #30363d;padding:8px 16px;flex-shrink:0}
#ctrl-row{display:flex;align-items:center;gap:10px;margin-bottom:6px}
.ctrl-btn{background:#21262d;border:1px solid #30363d;color:#e6edf3;border-radius:6px;padding:4px 10px;cursor:pointer;font-size:13px}
.ctrl-btn:hover{background:#30363d}
.ctrl-btn.active{background:#1f6feb;border-color:#1f6feb}
#slider{flex:1;accent-color:#1f6feb}
#speed-btns{display:flex;gap:4px}
#tick-row{display:flex;justify-content:space-between;padding:0 2px;overflow:hidden}
.tick-label{font-size:10px;color:#484f58;user-select:none;white-space:nowrap}

/* tooltip */
#tooltip{position:absolute;pointer-events:none;background:#161b22;border:1px solid #30363d;border-radius:6px;padding:8px 10px;font-size:12px;line-height:1.6;opacity:0;transition:opacity .15s;z-index:99}
</style>
</head>
<body>
<div id="topbar">
  <h1>PeMS08_FV 交通状态可视化</h1>
  <div id="legend">
    <span class="legend-label">慢(&lt;20)</span>
    <div class="legend-bar"></div>
    <span class="legend-label">快(80+)</span>
  </div>
  <select id="date-sel"></select>
  <span id="cur-time">—</span>
</div>

<div id="main">
  <div id="svg-wrap">
    <svg id="graph-svg"></svg>
    <div id="tooltip"></div>
  </div>
  <div id="panel">
    <h2>节点信息</h2>
    <div id="node-id" style="color:#484f58">未选中</div>
    <div id="metrics" style="display:none">
      <div class="metric-row"><span class="metric-label">流量 (辆/5min)</span><span class="metric-val" id="m-flow">—</span></div>
      <div class="metric-row"><span class="metric-label">占有率</span><span class="metric-val" id="m-occ">—</span></div>
      <div class="metric-row"><span class="metric-label">速度 (km/h)</span><span class="metric-val" id="m-speed">—</span></div>
      <div id="mini-speed-wrap">
        <div class="mini-title">速度（当日）</div>
        <svg class="mini" id="mini-speed" height="60"></svg>
      </div>
      <div id="mini-flow-wrap">
        <div class="mini-title">流量（当日）</div>
        <svg class="mini" id="mini-flow" height="60"></svg>
      </div>
    </div>
  </div>
</div>

<div id="controls">
  <div id="ctrl-row">
    <button class="ctrl-btn" id="btn-prev" title="上一步">&#9664;</button>
    <button class="ctrl-btn" id="btn-play">&#9654; 播放</button>
    <button class="ctrl-btn" id="btn-next" title="下一步">&#9654;&#x332;</button>
    <input type="range" id="slider" min="0" max="287" value="0" step="1"/>
    <div id="speed-btns">
      <button class="ctrl-btn active" data-speed="1">1×</button>
      <button class="ctrl-btn" data-speed="2">2×</button>
      <button class="ctrl-btn" data-speed="4">4×</button>
    </div>
  </div>
  <div id="tick-row"></div>
</div>

<script>
// ── 注入数据 ──────────────────────────────────────────────────────────────
__TOPOLOGY_DATA__
__TIMESERIES_DATA__

// ── 比例尺 ────────────────────────────────────────────────────────────────
const maxFlow    = TIMESERIES.meta.maxFlow || 300;
// 速度色阶：domain 对应高速公路实际区间（20~80 km/h），让差异更明显
const colorScale = d3.scaleLinear()
  .domain([20, 50, 80])
  .range(["#ff4444","#ffcc00","#44cc44"])
  .clamp(true);
const radiusScale = d3.scaleSqrt()
  .domain([0, maxFlow])
  .range([4, 18]);
const edgeWidthScale = d3.scaleSqrt()
  .domain([0, maxFlow])
  .range([0.6, 4]);

// ── 全局步长 ──────────────────────────────────────────────────────────────
const STEPS_PER_DAY = TIMESERIES.meta.timesteps;  // 288
const totalSteps    = TIMESERIES.dates.length * STEPS_PER_DAY;

function globalToDateStep(g) {
  const dayIdx  = Math.floor(g / STEPS_PER_DAY);
  const stepIdx = g % STEPS_PER_DAY;
  return { date: TIMESERIES.dates[dayIdx], step: stepIdx };
}

// ── 状态 ─────────────────────────────────────────────────────────────────
let globalStep  = 0;
let currentDate = TIMESERIES.dates[0];
let currentStep = 0;
let playTimer   = null;
let playSpeed   = 1;
let selectedId  = null;
let miniSpeedLine = null, miniFlowLine = null;
let miniXScale    = null;

const SPEED_MS = {1: 300, 2: 160, 4: 80};

// ── 日期下拉 ──────────────────────────────────────────────────────────────
const dateSel = document.getElementById("date-sel");
TIMESERIES.dates.forEach(d => {
  const opt = document.createElement("option");
  opt.value = d;
  opt.textContent = d;
  dateSel.appendChild(opt);
});
dateSel.addEventListener("change", e => {
  stopPlay();
  const dayIdx = TIMESERIES.dates.indexOf(e.target.value);
  if (dayIdx >= 0) updateToGlobalStep(dayIdx * STEPS_PER_DAY);
  if (selectedId !== null) drawMiniCharts(selectedId);
});

// ── 构建图 ────────────────────────────────────────────────────────────────
const svgEl = document.getElementById("graph-svg");
const svg   = d3.select(svgEl);
const W     = () => svgEl.clientWidth;
const H     = () => svgEl.clientHeight;

const gRoot = svg.append("g");

const zoom = d3.zoom().scaleExtent([0.1, 8]).on("zoom", e => {
  gRoot.attr("transform", e.transform);
});
svg.call(zoom);

const simulation = d3.forceSimulation(TOPOLOGY.nodes)
  .force("link", d3.forceLink(TOPOLOGY.links)
    .id(d => d.id)
    .distance(d => Math.max(20, d.cost / 800)))
  .force("charge", d3.forceManyBody().strength(-120))
  .force("center", d3.forceCenter(400, 300))
  .force("collide", d3.forceCollide().radius(d => getRadius(d.id) + 2))
  .stop();

const tickCount = Math.ceil(Math.log(simulation.alphaMin()) / Math.log(1 - simulation.alphaDecay()));
for (let i = 0; i < Math.min(tickCount, 300); i++) simulation.tick();

// ── SVG defs：箭头 + glow 滤镜 ──────────────────────────────────────────
const defs = svg.append("defs");
defs.append("marker")
  .attr("id","arrow").attr("viewBox","0 -4 8 8")
  .attr("refX",8).attr("refY",0)
  .attr("markerWidth",6).attr("markerHeight",6)
  .attr("orient","auto")
  .append("path").attr("d","M0,-4L8,0L0,4").attr("fill","#555e6a");

const glowFilter = defs.append("filter").attr("id","glow")
  .attr("x","-50%").attr("y","-50%").attr("width","200%").attr("height","200%");
glowFilter.append("feGaussianBlur").attr("stdDeviation","3").attr("result","blur");
const feMerge = glowFilter.append("feMerge");
feMerge.append("feMergeNode").attr("in","blur");
feMerge.append("feMergeNode").attr("in","SourceGraphic");

// ── 图层顺序：edges → particles → nodes ─────────────────────────────────
const gLinks    = gRoot.append("g");
const gParticles = gRoot.append("g").attr("pointer-events","none");
const gNodes    = gRoot.append("g");

const link = gLinks.selectAll("line")
  .data(TOPOLOGY.links)
  .join("line")
  .attr("stroke","#444c56").attr("stroke-width",1)
  .attr("stroke-opacity", 0.7)
  .attr("marker-end","url(#arrow)")
  .attr("x1", d => d.source.x).attr("y1", d => d.source.y)
  .attr("x2", d => targetX(d)).attr("y2", d => targetY(d));

// ── 粒子层 ───────────────────────────────────────────────────────────────
const particleT = TOPOLOGY.links.map(() => Math.random());
const particles = gParticles.selectAll("circle")
  .data(TOPOLOGY.links)
  .join("circle")
  .attr("r", 2.5)
  .attr("fill", "#888")
  .attr("opacity", 0.85);

const node = gNodes.selectAll("circle")
  .data(TOPOLOGY.nodes)
  .join("circle")
  .attr("cx", d => d.x).attr("cy", d => d.y)
  .attr("r",  d => getRadius(d.id))
  .attr("fill", d => getColor(d.id))
  .attr("stroke","#0d1117").attr("stroke-width",1.5)
  .style("cursor","pointer")
  .call(d3.drag()
    .on("start", dragStart)
    .on("drag",  dragged)
    .on("end",   dragEnd))
  .on("mouseover", showTooltip)
  .on("mousemove", moveTooltip)
  .on("mouseout",  hideTooltip)
  .on("click",     selectNode);

function fitView() {
  const xs = TOPOLOGY.nodes.map(d => d.x);
  const ys = TOPOLOGY.nodes.map(d => d.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const y0 = Math.min(...ys), y1 = Math.max(...ys);
  const cw = W(), ch = H();
  const scale = 0.85 * Math.min(cw/(x1-x0||1), ch/(y1-y0||1));
  svg.call(zoom.transform,
    d3.zoomIdentity.translate(cw/2 - scale*(x0+x1)/2, ch/2 - scale*(y0+y1)/2).scale(scale));
}
setTimeout(fitView, 50);

// ── 辅助 ─────────────────────────────────────────────────────────────────
function nodeData(id) {
  return (TIMESERIES.data[currentDate] || {})[String(id)] || null;
}
function getFlow(id)  { const nd = nodeData(id); return nd ? nd.flow[currentStep]  : null; }
function getSpeed(id) { const nd = nodeData(id); return nd ? nd.speed[currentStep] : null; }
function getRadius(id) { const f = getFlow(id);  return f == null ? 4 : radiusScale(f); }
function getColor(id)  { const s = getSpeed(id); return s == null ? "#484f58" : colorScale(s); }

function getEdgeFlow(d)  { return (( getFlow(d.source.id)||0) + (getFlow(d.target.id)||0)) / 2; }
function getEdgeSpeed(d) { return ((getSpeed(d.source.id)||0) + (getSpeed(d.target.id)||0)) / 2; }

function targetX(d) {
  const r = getRadius(d.target.id);
  const dx = d.target.x - d.source.x, dy = d.target.y - d.source.y;
  const dist = Math.sqrt(dx*dx+dy*dy)||1;
  return d.target.x - dx/dist*r;
}
function targetY(d) {
  const r = getRadius(d.target.id);
  const dx = d.target.x - d.source.x, dy = d.target.y - d.source.y;
  const dist = Math.sqrt(dx*dx+dy*dy)||1;
  return d.target.y - dy/dist*r;
}

// ── 核心刷新（全局步） ────────────────────────────────────────────────────
const slider = document.getElementById("slider");
slider.max = totalSteps - 1;

function updateToGlobalStep(g) {
  globalStep  = g;
  const { date, step } = globalToDateStep(g);
  currentDate = date;
  currentStep = step;

  // 同步日期下拉
  dateSel.value = currentDate;

  // 节点颜色 / 大小
  node.attr("r",    d => getRadius(d.id))
      .attr("fill", d => getColor(d.id))
      .attr("filter", d => {
        const f = getFlow(d.id);
        return (f != null && f > maxFlow * 0.6) ? "url(#glow)" : null;
      });

  // 边颜色 / 宽度
  link.attr("stroke",       d => { const spd = getEdgeSpeed(d); return spd > 0 ? colorScale(spd) : "#444c56"; })
      .attr("stroke-width", d => edgeWidthScale(getEdgeFlow(d)))
      .attr("stroke-opacity", 0.65);

  // 时间标签
  document.getElementById("cur-time").textContent =
    `${currentDate} ${TIMESERIES.timestamps[step] || ""}`;

  slider.value = g;
  if (selectedId !== null) updatePanel(selectedId);
}

// ── 节点信息面板 ─────────────────────────────────────────────────────────
function updatePanel(id) {
  const nd = nodeData(id);
  const f  = nd ? nd.flow[currentStep]       : null;
  const o  = nd ? nd.occupancy[currentStep]  : null;
  const s  = nd ? nd.speed[currentStep]      : null;
  document.getElementById("m-flow").textContent  = f  != null ? f.toFixed(0)           : "—";
  document.getElementById("m-occ").textContent   = o  != null ? (o*100).toFixed(1)+"%" : "—";
  document.getElementById("m-speed").textContent = s  != null ? s.toFixed(1)           : "—";
  if (miniSpeedLine && miniXScale) {
    const x = miniXScale(currentStep);
    miniSpeedLine.attr("x1", x).attr("x2", x);
    miniFlowLine.attr("x1", x).attr("x2", x);
  }
}

function selectNode(event, d) {
  event.stopPropagation();
  selectedId = d.id;
  node.attr("stroke", n => n.id === d.id ? "#58a6ff" : "#0d1117")
      .attr("stroke-width", n => n.id === d.id ? 2.5 : 1.5);
  document.getElementById("node-id").style.color = "#58a6ff";
  document.getElementById("node-id").textContent = `节点 #${d.id}`;
  document.getElementById("metrics").style.display = "block";
  updatePanel(d.id);
  drawMiniCharts(d.id);
}

function drawMiniCharts(id) {
  const nd    = nodeData(id);
  const steps = d3.range(TIMESERIES.meta.timesteps);
  const speeds = steps.map(i => nd ? nd.speed[i] : null);
  const flows  = steps.map(i => nd ? nd.flow[i]  : null);

  [["mini-speed", speeds, [0, 80]],
   ["mini-flow",  flows,  [0, maxFlow]]].forEach(([svgId, vals, yDom]) => {
    const svgNode = document.getElementById(svgId);
    const bw = svgNode.clientWidth || 196, bh = 60;
    const mg = {top:4, right:4, bottom:4, left:4};
    const iw = bw - mg.left - mg.right, ih = bh - mg.top - mg.bottom;

    const mSvg = d3.select(svgNode);
    mSvg.selectAll("*").remove();
    mSvg.attr("viewBox", `0 0 ${bw} ${bh}`);

    const xSc = d3.scaleLinear().domain([0, steps.length - 1]).range([0, iw]);
    const ySc = d3.scaleLinear().domain(yDom).range([ih, 0]).clamp(true);
    miniXScale = xSc;

    const g = mSvg.append("g").attr("transform", `translate(${mg.left},${mg.top})`);

    const line = d3.line()
      .defined((d, i) => vals[i] != null)
      .x((d, i) => xSc(i))
      .y(d => ySc(d == null ? 0 : d));

    g.append("path")
      .datum(vals)
      .attr("fill","none")
      .attr("stroke", svgId === "mini-speed" ? "#44cc44" : "#1f6feb")
      .attr("stroke-width", 1.2)
      .attr("d", line);

    const vx = xSc(currentStep);
    const vline = g.append("line")
      .attr("x1", vx).attr("x2", vx)
      .attr("y1", 0).attr("y2", ih)
      .attr("stroke","#f78166").attr("stroke-width",1.5);

    if (svgId === "mini-speed") miniSpeedLine = vline;
    else                        miniFlowLine  = vline;
  });
}

// ── Tooltip ───────────────────────────────────────────────────────────────
const tooltip = document.getElementById("tooltip");
function showTooltip(event, d) {
  const f = getFlow(d.id), s = getSpeed(d.id);
  const nd = nodeData(d.id);
  const o = nd ? nd.occupancy[currentStep] : null;
  tooltip.innerHTML =
    `<b>节点 #${d.id}</b><br/>` +
    `流量: ${f!=null?f.toFixed(0):"—"}<br/>` +
    `占有率: ${o!=null?(o*100).toFixed(1)+"%":"—"}<br/>` +
    `速度: ${s!=null?s.toFixed(1)+" km/h":"—"}`;
  tooltip.style.opacity = "1";
}
function moveTooltip(event) {
  const rect = svgEl.getBoundingClientRect();
  tooltip.style.left = (event.clientX - rect.left + 12) + "px";
  tooltip.style.top  = (event.clientY - rect.top  + 12) + "px";
}
function hideTooltip() { tooltip.style.opacity = "0"; }

// ── 拖拽 ─────────────────────────────────────────────────────────────────
function dragStart(event, d) { simulation.alphaTarget(0.05).restart(); d.fx=d.x; d.fy=d.y; }
function dragged(event, d)   { d.fx=event.x; d.fy=event.y; d.x=event.x; d.y=event.y; refreshPos(); }
function dragEnd(event, d)   { simulation.alphaTarget(0); d.fx=null; d.fy=null; }
simulation.on("tick", refreshPos);

function refreshPos() {
  link.attr("x1", d => d.source.x).attr("y1", d => d.source.y)
      .attr("x2", d => targetX(d)).attr("y2", d => targetY(d));
  node.attr("cx", d => d.x).attr("cy", d => d.y);
  // 粒子位置跟随节点布局（拖拽时即时更新）
  particles.each(function(d, i) {
    const t = particleT[i];
    d3.select(this)
      .attr("cx", d.source.x + t * (d.target.x - d.source.x))
      .attr("cy", d.source.y + t * (d.target.y - d.source.y));
  });
}

// ── 粒子动画（requestAnimationFrame） ────────────────────────────────────
let lastRaf = 0;
function rafLoop(ts) {
  const dt = Math.min((ts - lastRaf) / 1000, 0.1);
  lastRaf = ts;
  particles.each(function(d, i) {
    const spd = getEdgeSpeed(d);
    if (spd > 0) {
      // 速度视觉映射：80 km/h → t+=0.015/帧(~60fps)，约6s走完一条边
      particleT[i] = (particleT[i] + (spd / 80) * 0.015) % 1;
    }
    const t = particleT[i];
    d3.select(this)
      .attr("cx", d.source.x + t * (d.target.x - d.source.x))
      .attr("cy", d.source.y + t * (d.target.y - d.source.y))
      .attr("fill", spd > 0 ? colorScale(spd) : "#555")
      .attr("opacity", spd > 0 ? 0.9 : 0.3);
  });
  requestAnimationFrame(rafLoop);
}
requestAnimationFrame(rafLoop);

// ── 播放控制（连续多日） ──────────────────────────────────────────────────
const btnPlay = document.getElementById("btn-play");

function startPlay() {
  if (playTimer) return;
  btnPlay.textContent = "⏸ 暂停";
  btnPlay.classList.add("active");
  function tick() {
    const next = (globalStep + 1) % totalSteps;
    updateToGlobalStep(next);
    playTimer = setTimeout(tick, SPEED_MS[playSpeed]);
  }
  playTimer = setTimeout(tick, SPEED_MS[playSpeed]);
}
function stopPlay() {
  if (!playTimer) return;
  clearTimeout(playTimer); playTimer = null;
  btnPlay.textContent = "▶ 播放";
  btnPlay.classList.remove("active");
}
function togglePlay() { playTimer ? stopPlay() : startPlay(); }

btnPlay.addEventListener("click", togglePlay);
document.getElementById("btn-prev").addEventListener("click", () => {
  stopPlay();
  updateToGlobalStep((globalStep - 1 + totalSteps) % totalSteps);
});
document.getElementById("btn-next").addEventListener("click", () => {
  stopPlay();
  updateToGlobalStep((globalStep + 1) % totalSteps);
});
slider.addEventListener("input", e => { stopPlay(); updateToGlobalStep(+e.target.value); });

document.getElementById("speed-btns").addEventListener("click", e => {
  const btn = e.target.closest("[data-speed]");
  if (!btn) return;
  document.querySelectorAll("[data-speed]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  playSpeed = +btn.dataset.speed;
  if (playTimer) { stopPlay(); startPlay(); }
});

// ── 底部刻度（多日，每天 4 个标签） ─────────────────────────────────────
(function() {
  const row  = document.getElementById("tick-row");
  const nDays = TIMESERIES.dates.length;
  // 每天显示 00:00 / 06:00 / 12:00 / 18:00（step 0/72/144/216）
  const tickSteps = [0, 72, 144, 216];
  TIMESERIES.dates.forEach((dateStr, di) => {
    tickSteps.forEach(s => {
      const g = di * STEPS_PER_DAY + s;
      const span = document.createElement("span");
      span.className = "tick-label";
      const hh = String(s * TIMESERIES.meta.interval_minutes / 60 | 0).padStart(2,"0");
      // 仅在每天 00:00 刻度显示日期，其余只显示时刻
      span.textContent = s === 0 ? `${dateStr.slice(5)} 00:00` : `${hh}:00`;
      span.style.flex = "0 0 auto";
      row.appendChild(span);
    });
  });
  // 末尾加一个 24:00 for last day
  const endSpan = document.createElement("span");
  endSpan.className = "tick-label";
  endSpan.textContent = `${TIMESERIES.dates[nDays-1].slice(5)} 24:00`;
  endSpan.style.flex = "0 0 auto";
  row.appendChild(endSpan);
  // 用 flex + justify-content:space-between 自动分布
  row.style.justifyContent = "space-between";
})();

// ── 初始渲染 ─────────────────────────────────────────────────────────────
updateToGlobalStep(0);
</script>
</body>
</html>
"""


# ── 4. 主程序 ────────────────────────────────────────────────────────────────
def main():
    dates = build_dates(DATE_START, DATE_END)
    print(f"Date range: {DATE_START} ~ {DATE_END}  ({len(dates)} days)")

    print("Loading topology...")
    topology = load_topology()
    node_ids = [n["id"] for n in topology["nodes"]]
    print(f"  nodes: {len(topology['nodes'])}, edges: {len(topology['links'])}")

    print("Loading timeseries...")
    timeseries = load_timeseries(node_ids, dates)
    print(f"  timesteps: {timeseries['meta']['timesteps']}, maxFlow: {timeseries['meta']['maxFlow']:.1f}")

    topo_json = json.dumps(topology,   separators=(",", ":"), ensure_ascii=False)
    ts_json   = json.dumps(timeseries, separators=(",", ":"), ensure_ascii=False)

    html = HTML_TEMPLATE.replace(
        "__TOPOLOGY_DATA__",  f"const TOPOLOGY = {topo_json};"
    ).replace(
        "__TIMESERIES_DATA__", f"const TIMESERIES = {ts_json};"
    )

    os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)

    size_mb = os.path.getsize(OUT_HTML) / 1024 / 1024
    print(f"\n[OK] Generated: {OUT_HTML}")
    print(f"  File size: {size_mb:.2f} MB")
    print("  Open index.html in browser directly (no server needed).")


if __name__ == "__main__":
    main()
