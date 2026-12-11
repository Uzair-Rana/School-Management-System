// Chart option builders for the analytics board (Apache ECharts).
// Rules (dataviz skill): fixed categorical order, one y-axis only, thin marks, rounded data ends,
// hairline grid, tooltips on every mark, legend for >= 2 series, a table view for every chart.

// Validated reference palette (light), fixed order - never cycled or re-ordered by rank.
export const SERIES = ["#2c5aa8", "#e0951a", "#2f8a63", "#7c5bb5", "#d0563c", "#2a9fd6", "#b5476e", "#8a8a2e"]; // school theme: blazer navy, pencil, chalk green, plum, brick, sky, rose, olive
const SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]; // sequential blue
const INK = "#1f1c17";
const INK2 = "#6b6455";
const GRID = "#eee8da";
const AXIS = "#d4ccb9";
const FONT = '"Plus Jakarta Sans", Inter, system-ui, -apple-system, "Segoe UI", sans-serif';

export const CHART_TYPES = {
  line: "Line",
  area: "Area",
  bar: "Column",
  stackedBar: "Stacked column",
  stackedArea: "Stacked area",
  hbar: "Bar (horizontal)",
  stackedHbar: "Stacked bar",
  pie: "Pie",
  donut: "Donut",
  rose: "Rose (Nightingale)",
  funnel: "Funnel",
  treemap: "Treemap",
  radar: "Radar",
  heatmap: "Heatmap",
  gauge: "Gauge",
  ring: "Progress ring",
  table: "Table",
};

/** Which chart types fit a dataset (by its kind and shape). */
export function typesFor(ds) {
  const d = ds.data || {};
  const nSeries = d.series?.length || 0;
  const nCats = d.x?.length || d.items?.length || 0;
  switch (ds.kind) {
    case "series":
      return ["line", "area", "bar", ...(nSeries > 1 ? ["stackedBar", "stackedArea"] : []), "table"];
    case "category":
      return ["bar", "hbar", ...(nSeries > 1 ? ["stackedBar", "stackedHbar"] : []), "line",
        ...(nCats >= 3 ? ["radar"] : []), ...(nSeries === 1 ? ["treemap"] : []),
        ...(nSeries === 1 && nCats <= 8 ? ["donut", "pie"] : []), "table"];
    case "parts":
      return ["donut", "pie", "rose", "hbar", "bar", "funnel", "treemap", "table"];
    case "matrix":
      return ["heatmap", "table"];
    case "ratio":
      return ["gauge", "ring", "table"];
    default:
      return ["table"];
  }
}

export function fmt(v, unit) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (unit === "PKR") {
    const n = Number(v);
    if (Math.abs(n) >= 1e7) return `Rs ${(n / 1e7).toFixed(2)} Cr`;
    if (Math.abs(n) >= 1e5) return `Rs ${(n / 1e5).toFixed(1)} L`;
    return `Rs ${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  }
  if (unit === "%") return `${Number(v).toFixed(1)}%`;
  return Number(v).toLocaleString();
}

const axisCommon = {
  axisLine: { lineStyle: { color: AXIS } },
  axisTick: { show: false },
  axisLabel: { color: INK2, fontFamily: FONT, fontSize: 11 },
  splitLine: { lineStyle: { color: GRID, type: "solid" } },
};

function base(ds, extra = {}) {
  return {
    color: SERIES,
    textStyle: { fontFamily: FONT, color: INK },
    animationDuration: 600,
    tooltip: {
      confine: true,
      backgroundColor: "#ffffff",
      borderColor: "rgba(11,11,11,0.10)",
      textStyle: { color: INK, fontSize: 12 },
      extraCssText: "box-shadow:0 4px 16px rgba(0,0,0,.08);border-radius:8px;",
      valueFormatter: (v) => fmt(v, ds.unit),
    },
    ...extra,
  };
}

const legend = (show) => (show ? { legend: { top: 0, left: 0, icon: "roundRect", itemWidth: 10, itemHeight: 10, textStyle: { color: INK2, fontSize: 12 } } } : {});

function cartesian(ds, type) {
  const d = ds.data;
  const horizontal = type === "hbar" || type === "stackedHbar";
  const stacked = type === "stackedBar" || type === "stackedArea" || type === "stackedHbar";
  const isBar = ["bar", "hbar", "stackedBar", "stackedHbar"].includes(type);
  const isArea = type === "area" || type === "stackedArea";
  const many = d.series.length > 1;
  const catAxis = { type: "category", data: d.x, ...axisCommon, splitLine: { show: false }, axisLabel: { ...axisCommon.axisLabel, hideOverlap: true } };
  const valAxis = { type: "value", ...axisCommon, axisLine: { show: false }, axisLabel: { ...axisCommon.axisLabel, formatter: (v) => fmt(v, ds.unit) }, ...(ds.unit === "%" ? { max: 100 } : {}) };
  const n = d.series.length;
  return base(ds, {
    ...legend(many),
    grid: { left: 8, right: 16, top: many ? 32 : 12, bottom: 8, containLabel: true },
    tooltip: { ...base(ds).tooltip, trigger: "axis", axisPointer: { type: isBar ? "shadow" : "line", lineStyle: { color: AXIS } } },
    xAxis: horizontal ? valAxis : catAxis,
    yAxis: horizontal ? { ...catAxis, inverse: true } : valAxis,
    series: d.series.map((s, i) => ({
      name: s.name,
      type: isBar ? "bar" : "line",
      data: s.data,
      stack: stacked ? "total" : undefined,
      smooth: isBar ? false : 0.3,
      smoothMonotone: "x", // no overshoot below zero or above 100%
      showSymbol: !isBar && (d.x?.length || 0) <= 16,
      symbolSize: 8,
      lineStyle: { width: 2 },
      areaStyle: isArea ? { opacity: stacked ? 0.55 : 0.18 } : undefined,
      barMaxWidth: 28,
      barGap: "8%",
      itemStyle: isBar
        ? {
            // round only the data end (the last segment of a stack); 2px surface gap between fills
            borderRadius: stacked ? (i === n - 1 ? (horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]) : 0) : horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0],
            borderColor: "#ffffff",
            borderWidth: stacked ? 1 : 0,
          }
        : undefined,
      emphasis: { focus: "series" },
    })),
  });
}

function partsItems(ds) {
  if (ds.kind === "parts") return ds.data.items;
  // single-series category -> parts
  return ds.data.x.map((x, i) => ({ name: x, value: ds.data.series[0].data[i] }));
}

function pieLike(ds, type) {
  const items = partsItems(ds).filter((i) => i.value);
  const total = items.reduce((a, b) => a + Number(b.value || 0), 0);
  const radius = type === "donut" ? ["44%", "64%"] : type === "rose" ? ["16%", "66%"] : ["0%", "64%"];
  return base(ds, {
    ...legend(true),
    tooltip: { ...base(ds).tooltip, trigger: "item", formatter: (p) => `${p.marker} ${p.name}<br/><b>${fmt(p.value, ds.unit)}</b> · ${p.percent}%` },
    series: [{
      type: "pie",
      radius,
      center: ["50%", "56%"],
      roseType: type === "rose" ? "radius" : undefined,
      itemStyle: { borderColor: "#ffffff", borderWidth: 2, borderRadius: type === "pie" ? 0 : 4 },
      // Names are in the legend; slices carry only their share, so labels never run off narrow cards.
      label: { color: INK2, fontSize: 11, formatter: (p) => `${p.percent}%` },
      labelLine: { length: 8, length2: 6, lineStyle: { color: AXIS } },
      labelLayout: { hideOverlap: true },
      minShowLabelAngle: 4,
      data: items,
    }],
    ...(type === "donut"
      ? { graphic: [{ type: "text", left: "center", top: "52%", style: { text: fmt(total, ds.unit), fontSize: 16, fontWeight: 600, fill: INK, fontFamily: FONT } }] }
      : {}),
  });
}

function funnel(ds) {
  const items = [...partsItems(ds)].sort((a, b) => b.value - a.value);
  return base(ds, {
    ...legend(true),
    tooltip: { ...base(ds).tooltip, trigger: "item" },
    series: [{ type: "funnel", top: 36, bottom: 8, left: "10%", width: "80%", gap: 2, sort: "descending",
      label: { color: "#ffffff", fontSize: 11, formatter: (p) => `${p.name}: ${fmt(p.value, ds.unit)}` },
      itemStyle: { borderColor: "#ffffff", borderWidth: 2 }, data: items }],
  });
}

function treemap(ds) {
  return base(ds, {
    tooltip: { ...base(ds).tooltip, trigger: "item", formatter: (p) => `${p.name}<br/><b>${fmt(p.value, ds.unit)}</b>` },
    series: [{
      type: "treemap", roam: false, nodeClick: false, breadcrumb: { show: false }, top: 4, left: 4, right: 4, bottom: 4,
      itemStyle: { borderColor: "#ffffff", borderWidth: 2, gapWidth: 2, borderRadius: 4 },
      label: { color: "#ffffff", fontSize: 12, formatter: (p) => `${p.name}\n${fmt(p.value, ds.unit)}` },
      data: partsItems(ds).map((it, i) => ({ ...it, itemStyle: { color: SERIES[i % SERIES.length] } })),
    }],
  });
}

function radar(ds) {
  const d = ds.data;
  const max = Math.max(1, ...d.series.flatMap((s) => s.data.map(Number)));
  return base(ds, {
    ...legend(d.series.length > 1),
    tooltip: { ...base(ds).tooltip, trigger: "item" },
    radar: {
      indicator: d.x.map((x) => ({ name: x, max: ds.unit === "%" ? 100 : Math.ceil(max * 1.1) })),
      radius: "68%", center: ["50%", "56%"],
      axisName: { color: INK2, fontSize: 11 },
      splitLine: { lineStyle: { color: GRID } }, splitArea: { show: false }, axisLine: { lineStyle: { color: GRID } },
    },
    series: [{ type: "radar", symbolSize: 6, lineStyle: { width: 2 }, areaStyle: { opacity: 0.15 },
      data: d.series.map((s) => ({ name: s.name, value: s.data })) }],
  });
}

function heatmap(ds) {
  const d = ds.data;
  const vals = d.values.map((v) => v[2]).filter((v) => v != null);
  return base(ds, {
    tooltip: { ...base(ds).tooltip, trigger: "item", formatter: (p) => `${d.y[p.value[1]]}, week of ${d.x[p.value[0]]}<br/><b>${fmt(p.value[2], ds.unit)}</b>` },
    grid: { left: 8, right: 8, top: 8, bottom: 48, containLabel: true },
    xAxis: { type: "category", data: d.x, ...axisCommon, splitLine: { show: false } },
    yAxis: { type: "category", data: d.y, inverse: true, ...axisCommon, splitLine: { show: false } },
    visualMap: { min: Math.floor(Math.min(...vals, 100)), max: 100, calculable: false, orient: "horizontal", left: "center", bottom: 0,
      itemWidth: 12, itemHeight: 120, inRange: { color: SEQ }, textStyle: { color: INK2, fontSize: 11 }, formatter: (v) => `${Number(v).toFixed(0)}%` },
    series: [{ type: "heatmap", data: d.values, itemStyle: { borderColor: "#ffffff", borderWidth: 2, borderRadius: 4 },
      label: { show: d.x.length <= 10, color: INK, fontSize: 10, formatter: (p) => (p.value[2] == null ? "" : `${Math.round(p.value[2])}`) },
      emphasis: { itemStyle: { borderColor: INK, borderWidth: 1 } } }],
  });
}

function gauge(ds, type) {
  const v = ds.data.value ?? 0;
  if (type === "ring")
    return base(ds, {
      series: [{ type: "gauge", startAngle: 90, endAngle: -270, radius: "86%", pointer: { show: false },
        progress: { show: true, roundCap: true, width: 14, itemStyle: { color: SERIES[0] } },
        axisLine: { lineStyle: { width: 14, color: [[1, "#efe9dc"]] } }, splitLine: { show: false }, axisTick: { show: false }, axisLabel: { show: false },
        detail: { valueAnimation: true, offsetCenter: [0, 0], fontSize: 26, fontWeight: 700, color: INK, formatter: (x) => fmt(x, "%") },
        title: { offsetCenter: [0, "30%"], fontSize: 12, color: INK2 },
        data: [{ value: v, name: ds.data.label }] }],
    });
  return base(ds, {
    series: [{ type: "gauge", min: 0, max: 100, radius: "92%", center: ["50%", "60%"], startAngle: 200, endAngle: -20,
      progress: { show: true, width: 14, roundCap: true, itemStyle: { color: SERIES[0] } },
      axisLine: { roundCap: true, lineStyle: { width: 14, color: [[1, "#efe9dc"]] } },
      pointer: { length: "55%", width: 4, itemStyle: { color: INK } }, anchor: { show: true, size: 10, itemStyle: { color: INK } },
      axisTick: { show: false }, splitLine: { length: 6, lineStyle: { color: AXIS } }, axisLabel: { color: INK2, fontSize: 10, distance: 18 },
      detail: { valueAnimation: true, offsetCenter: [0, "38%"], fontSize: 24, fontWeight: 700, color: INK, formatter: (x) => fmt(x, "%") },
      title: { offsetCenter: [0, "62%"], fontSize: 12, color: INK2 },
      data: [{ value: v, name: ds.data.label }] }],
  });
}

export function buildOption(ds, type) {
  if (!ds?.data) return null;
  switch (type) {
    case "line": case "area": case "bar": case "stackedBar": case "stackedArea": case "hbar": case "stackedHbar":
      if (ds.kind === "parts") return cartesian({ ...ds, data: { x: ds.data.items.map((i) => i.name), series: [{ name: ds.title, data: ds.data.items.map((i) => i.value) }] } }, type);
      return cartesian(ds, type);
    case "pie": case "donut": case "rose":
      return pieLike(ds, type);
    case "funnel":
      return funnel(ds);
    case "treemap":
      return treemap(ds);
    case "radar":
      return radar(ds);
    case "heatmap":
      return heatmap(ds);
    case "gauge": case "ring":
      return gauge(ds, type);
    default:
      return null;
  }
}

/** Rows for the table view and the Excel / CSV export. */
export function toRows(ds) {
  const d = ds.data;
  if (!d) return { header: [], rows: [] };
  if (ds.kind === "series" || ds.kind === "category")
    return { header: [ds.kind === "series" ? "Period" : "Category", ...d.series.map((s) => s.name)], rows: d.x.map((x, i) => [x, ...d.series.map((s) => s.data[i])]) };
  if (ds.kind === "parts") {
    const total = d.items.reduce((a, b) => a + Number(b.value || 0), 0);
    return { header: ["Item", "Value", "Share %"], rows: d.items.map((it) => [it.name, it.value, total ? +((100 * it.value) / total).toFixed(1) : 0]) };
  }
  if (ds.kind === "matrix") return { header: ["Week of", ...d.y], rows: d.x.map((x, xi) => [x, ...d.y.map((_, yi) => d.values.find((v) => v[0] === xi && v[1] === yi)?.[2] ?? "")]) };
  if (ds.kind === "ratio") return { header: ["Measure", "Value %"], rows: [[ds.title, d.value]] };
  return { header: [], rows: [] };
}
