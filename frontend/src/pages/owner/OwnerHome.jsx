import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { qs } from "../../api";
import EChart from "../../components/charts/EChart";
import { CHART_TYPES, buildOption, fmt, toRows, typesFor } from "../../components/charts/charts";
import { downloadCsv, downloadPng, downloadWorkbook } from "../../components/charts/exporters";
import PlanCards from "../../components/PlanCards";
import { Button, Modal, Select, cx, useApi } from "../../components/ui";
import { useAttendance, useLive, useSession } from "../../session";
import Icon from "../../components/icons";
import { Hero, HeroChip, SectionTitle, firstName, greeting } from "../../components/visuals";

// ---------------------------------------------------------------- layout
const SIZES = { third: "lg:col-span-2", half: "lg:col-span-3", twoThirds: "lg:col-span-4", full: "lg:col-span-6" };
const DEFAULT_LAYOUT = [
  // rows add up to full width: thirds, then full-width trends, then halves
  { ds: "collection_rate", type: "gauge", size: "third" },
  { ds: "attendance_rate", type: "ring", size: "third" },
  { ds: "fee_status", type: "donut", size: "third" },
  { ds: "fees_trend", type: "bar", size: "full" },
  { ds: "attendance_trend", type: "area", size: "full" },
  { ds: "attendance_by_source", type: "donut", size: "third" },
  { ds: "attendance_source_trend", type: "stackedBar", size: "twoThirds" },
  { ds: "attendance_status", type: "hbar", size: "third" },
  { ds: "students_by_gender", type: "pie", size: "third" },
  { ds: "collection_methods", type: "donut", size: "third" },
  { ds: "students_by_class", type: "stackedBar", size: "half" },
  { ds: "attendance_by_class", type: "hbar", size: "half" },
  { ds: "dues_by_class", type: "bar", size: "half" },
  { ds: "attendance_heatmap", type: "heatmap", size: "half" },
  { ds: "admissions_trend", type: "line", size: "half" },
  { ds: "teacher_load", type: "hbar", size: "half" },
  { ds: "checkin_times", type: "bar", size: "full" },
].map((w, i) => ({ ...w, id: `w${i}` }));

function useLayout(key) {
  const [layout, setLayout] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(key)) || DEFAULT_LAYOUT;
    } catch {
      return DEFAULT_LAYOUT;
    }
  });
  useEffect(() => localStorage.setItem(key, JSON.stringify(layout)), [key, layout]);
  return [layout, setLayout];
}

// ---------------------------------------------------------------- date range
const iso = (d) => d.toLocaleDateString("en-CA");
const daysAgo = (n) => iso(new Date(Date.now() - n * 864e5));
const PRESETS = [
  { key: "30d", label: "Last 30 days", range: () => [daysAgo(29), iso(new Date())] },
  { key: "90d", label: "Last 90 days", range: () => [daysAgo(89), iso(new Date())] },
  { key: "6m", label: "Last 6 months", range: () => [daysAgo(182), iso(new Date())] },
  { key: "12m", label: "Last 12 months", range: () => [daysAgo(364), iso(new Date())] },
  { key: "mtd", label: "This month", range: () => [iso(new Date()).slice(0, 8) + "01", iso(new Date())] },
  { key: "custom", label: "Custom range" },
];

export default function OwnerHome() {
  const { school, user } = useSession();
  const [preset, setPreset] = useState("6m");
  const [custom, setCustom] = useState([daysAgo(89), iso(new Date())]);
  const [campus, setCampus] = useState("");
  const att = useAttendance();
  const [source, setSource] = useState(""); // "" all, TEACHER online, BIOMETRIC device (HYBRID only)
  useEffect(() => { if (att.method !== "HYBRID") setSource(""); }, [att.method]);
  const [from, to] = preset === "custom" ? custom : PRESETS.find((p) => p.key === preset).range();
  const live = useLive("attendance", "fees", "settings");
  const [board, , boardError] = useApi(`analytics/board${qs({ from, to, campus, source })}`, [from, to, campus, source, att.method, live]);
  const [layout, setLayout] = useLayout(`erp.board.v4.${school?.schema}.${user?.id || user?.email}`);
  const [adding, setAdding] = useState(false);
  const datasets = useMemo(() => Object.fromEntries((board?.datasets || []).map((d) => [d.key, d])), [board]);
  const ready = Boolean(board?.datasets);

  const update = (id, patch) => setLayout((l) => l.map((w) => (w.id === id ? { ...w, ...patch } : w)));
  const remove = (id) => setLayout((l) => l.filter((w) => w.id !== id));
  const move = (id, dir) =>
    setLayout((l) => {
      const i = l.findIndex((w) => w.id === id);
      const j = i + dir;
      if (j < 0 || j >= l.length) return l;
      const n = [...l];
      [n[i], n[j]] = [n[j], n[i]];
      return n;
    });

  const k = board?.kpis;
  return (
    <div>
      <Hero
        eyebrow={`${greeting()}, ${firstName(user)}!`}
        title={school?.name || "Your school"}
        subtitle={<>{school?.plan} plan · <Link to="/owner/settings?tab=agency" className="underline decoration-white/30 underline-offset-2 hover:decoration-white">{school?.url?.replace(/^https?:\/\//, "")}</Link> · Your whole school in numbers.</>}
        actions={
          <>
            <button onClick={() => setAdding(true)} className="inline-flex items-center gap-1.5 rounded-lg bg-pencil-300 px-3.5 py-2 text-sm font-semibold text-chalk-900 shadow-sm transition hover:bg-pencil-200">
              <Icon name="plus" className="h-4 w-4" /> Add chart
            </button>
            <button onClick={() => board && downloadWorkbook(board.datasets, board.kpis, school?.name || "agency", board.range)} className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-3.5 py-2 text-sm font-semibold text-white ring-1 ring-white/20 transition hover:bg-white/20">
              <Icon name="download" className="h-4 w-4" /> Export to Excel
            </button>
          </>
        }
      >
        <HeroChip icon="student" value={k?.students?.toLocaleString() ?? "—"} label="students" />
        <HeroChip icon="check" value={fmt(k?.attendance_rate, "%")} label="attendance" />
        <HeroChip icon="coins" value={fmt(k?.collection_rate, "%")} label="fees collected" />
      </Hero>

      {/* Filters: one row, above every chart */}
      <div className="mb-5 flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm">
        <Icon name="calendar" className="ml-1.5 h-4 w-4 text-slate-400" />
        <div className="flex flex-wrap gap-1">
          {PRESETS.map((p) => (
            <button key={p.key} onClick={() => setPreset(p.key)} className={cx("rounded-lg px-3 py-1.5 text-sm font-medium", preset === p.key ? "bg-chalk-700 text-white shadow-sm" : "text-slate-600 hover:bg-slate-100")}>
              {p.label}
            </button>
          ))}
        </div>
        {preset === "custom" && (
          <div className="flex items-center gap-1 text-sm">
            <input type="date" className="input w-auto py-1" value={custom[0]} onChange={(e) => setCustom([e.target.value, custom[1]])} />
            <span className="text-slate-400">to</span>
            <input type="date" className="input w-auto py-1" value={custom[1]} onChange={(e) => setCustom([custom[0], e.target.value])} />
          </div>
        )}
        {att.method !== "HYBRID" ? (
          <Link to="/owner/settings?tab=attendance" className="rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-600 hover:text-indigo-700" title="Change in Settings → Attendance">
            Attendance: {att.method === "BIOMETRIC" ? "🖐 Biometric" : "📱 Online"}
          </Link>
        ) : (
        <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5" role="group" aria-label="Attendance source">
          <span className="px-2 text-xs font-medium text-slate-500">Attendance:</span>
          {[["", "All"], ["TEACHER", "📱 Online"], ["BIOMETRIC", "🖐 Biometric"]].map(([v, l]) => (
            <button key={v} onClick={() => setSource(v)} title={v === "TEACHER" ? "Marked by teachers in the app" : v === "BIOMETRIC" ? "Fingerprint / face device punches" : "Both sources"}
              className={cx("rounded-md px-2.5 py-1 text-sm font-medium", source === v ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
              {l}
            </button>
          ))}
        </div>
        )}
        {board?.campuses?.length > 1 && (
          <div className="ml-auto w-52">
            <Select className="py-1.5" value={campus} onChange={(e) => setCampus(e.target.value)} placeholder="All campuses" options={board.campuses.map((c) => ({ value: c.id, label: c.name }))} />
          </div>
        )}
      </div>

      {boardError && (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-800">
          Could not load the dashboard data: {boardError}
        </div>
      )}

      {/* KPI tiles */}
      <div className="mb-2 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi icon="student" label="Students" value={k?.students?.toLocaleString()} sub={`${k?.new_admissions ?? 0} new in range`} accent="chalk" />
        <Kpi icon="teacher" label="Teachers" value={k?.teachers?.toLocaleString()} sub={k?.students && k?.teachers ? `1 per ${Math.round(k.students / k.teachers)} students` : ""} accent="indigo" />
        <Kpi icon="family" label="Parents" value={k?.parents?.toLocaleString()} sub="with app logins" accent="pencil" />
        <Kpi icon="check" label={source === "BIOMETRIC" ? "Attendance · biometric" : source === "TEACHER" ? "Attendance · online" : "Attendance"} value={fmt(k?.attendance_rate, "%")} sub={k?.biometric_share ? `${k?.absent_today ?? 0} absent · ${fmt(k.biometric_share, "%")} biometric` : `${k?.absent_today ?? 0} absent today`} accent="chalk" />
        <Kpi icon="invoice" label="Billed" value={fmt(k?.billed, "PKR")} sub="fees in range" accent="indigo" />
        <Kpi icon="wallet" label="Collected" value={fmt(k?.collected, "PKR")} sub={`${fmt(k?.collection_rate, "%")} of billed`} accent="chalk" />
        <Kpi icon="coins" label="Outstanding" value={fmt(k?.pending, "PKR")} sub="still to collect" accent="pencil" />
        <Kpi icon="alert" label="Defaulters" value={k?.defaulters?.toLocaleString()} sub="vouchers past due" accent="brick" />
      </div>

      <SectionTitle icon="chart" right={<span className="text-xs text-slate-500">Change a chart's type, width or order from its ⋯ menu</span>}>Your board</SectionTitle>

      {/* Chart grid */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-6">
        {layout.filter((w) => !ready || datasets[w.ds]).map((w, i) => (
          <Widget key={w.id} w={w} ds={datasets[w.ds]} loading={!ready && !boardError} first={i === 0} last={i === layout.length - 1}
            onType={(type) => update(w.id, { type })} onSize={(size) => update(w.id, { size })}
            onRemove={() => remove(w.id)} onMove={(d) => move(w.id, d)} isOwner={user?.role === "OWNER"} />
        ))}
        {layout.length === 0 && (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-slate-500 lg:col-span-6">
            Your board is empty. <button className="font-medium text-indigo-700 underline" onClick={() => setAdding(true)}>Add a chart</button> or{" "}
            <button className="font-medium text-indigo-700 underline" onClick={() => setLayout(DEFAULT_LAYOUT)}>restore the default board</button>.
          </div>
        )}
      </div>
      <div className="mt-3 text-right">
        <button className="text-xs text-slate-500 hover:text-indigo-700 hover:underline" onClick={() => setLayout(DEFAULT_LAYOUT)}>Reset board to default</button>
      </div>

      <AddChart open={adding} onClose={() => setAdding(false)} datasets={board?.datasets || []}
        onAdd={(w) => (setLayout((l) => [...l, { ...w, id: `w${Date.now()}` }]), setAdding(false))} />

      {user?.role === "OWNER" && (
        <section className="mt-8">
          <h2 className="mb-1 font-display text-xl font-semibold">Subscription packages</h2>
          <p className="mb-4 text-sm text-slate-500">Higher packages unlock the 🔒 charts above, plus more features.</p>
          <PlanCards compact />
        </section>
      )}
    </div>
  );
}

const KPI_ACCENT = {
  indigo: ["bg-indigo-50 text-indigo-700", "bg-indigo-600"],
  chalk: ["bg-chalk-50 text-chalk-600", "bg-chalk-500"],
  pencil: ["bg-pencil-50 text-pencil-600", "bg-pencil-400"],
  brick: ["bg-brick-50 text-brick-600", "bg-brick-500"],
};

function Kpi({ label, value, sub, accent = "indigo", icon }) {
  const a = KPI_ACCENT[accent];
  return (
    <div className="rise relative overflow-hidden rounded-xl border border-slate-200 bg-white p-4 shadow-[0_1px_2px_rgba(31,28,23,0.04),0_4px_14px_-6px_rgba(31,28,23,0.08)]">
      <span className={cx("absolute left-4 top-0 h-1 w-10 rounded-b", a[1])} />
      <div className="flex items-start gap-3">
        <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-xl", a[0])}><Icon name={icon} /></span>
        <div className="min-w-0">
          <div className="truncate text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">{label}</div>
          <div className="mt-1 truncate font-display text-2xl font-semibold leading-none text-slate-900" title={value}>{value ?? "—"}</div>
          <div className="mt-1.5 truncate text-[11px] text-slate-500" title={sub}>{sub}</div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- one chart card
function Widget({ w, ds, loading, onType, onSize, onRemove, onMove, first, last, isOwner }) {
  const chartRef = useRef(null);
  const [menu, setMenu] = useState(false);
  const types = ds?.data ? typesFor(ds) : [];
  const type = types.includes(w.type) ? w.type : types[0];
  const option = useMemo(() => (ds?.data && type !== "table" ? buildOption(ds, type) : null), [ds, type]);
  const height = w.size === "full" ? 300 : ds?.kind === "ratio" ? 230 : 280;
  const empty = ds?.data && toRows(ds).rows.length === 0;

  return (
    <section className={cx("rise group flex flex-col rounded-xl border border-slate-200 bg-white shadow-[0_1px_2px_rgba(31,28,23,0.04),0_4px_14px_-6px_rgba(31,28,23,0.08)] transition hover:shadow-md", SIZES[w.size] || SIZES.half)}>
      <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
        <div className="min-w-0">
          <h3 className="truncate font-display text-[15px] font-semibold text-slate-900">{ds?.title || w.ds}</h3>
          {ds?.unit && <div className="text-[11px] text-slate-400">{ds.unit === "PKR" ? "Amounts in PKR" : ds.unit === "%" ? "Percent" : `Count of ${ds.unit}`}</div>}
        </div>
        {ds && !ds.locked && (
          <div className="flex items-center gap-1">
            <select className="rounded-md border border-slate-200 bg-slate-50 px-1.5 py-1 text-xs text-slate-700 outline-none hover:border-indigo-300 focus:border-indigo-400" value={type} onChange={(e) => onType(e.target.value)} title="Chart type">
              {types.map((t) => <option key={t} value={t}>{CHART_TYPES[t]}</option>)}
            </select>
            <div className="relative">
              <button className="rounded-md px-2 py-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={() => setMenu((m) => !m)} aria-label="Chart options">⋯</button>
              {menu && (
                <div className="absolute right-0 z-20 mt-1 w-48 rounded-lg border border-slate-200 bg-white py-1 text-sm shadow-lg" onMouseLeave={() => setMenu(false)}>
                  <MenuItem onClick={() => (onType("table"), setMenu(false))}>▦ Show as table</MenuItem>
                  <MenuItem onClick={() => (downloadCsv(ds), setMenu(false))}>⬇ CSV (Excel / Google Sheets)</MenuItem>
                  {type !== "table" && <MenuItem onClick={() => (downloadPng(chartRef.current?.png(), ds.title), setMenu(false))}>🖼 Download image</MenuItem>}
                  <div className="my-1 border-t border-slate-100" />
                  <div className="px-3 py-1 text-[11px] uppercase tracking-wide text-slate-400">Width</div>
                  <div className="flex gap-1 px-3 pb-1">
                    {[["third", "⅓"], ["half", "½"], ["twoThirds", "⅔"], ["full", "Full"]].map(([s, l]) => (
                      <button key={s} onClick={() => onSize(s)} className={cx("flex-1 rounded border px-1 py-0.5 text-xs", w.size === s ? "border-indigo-500 bg-indigo-50 text-indigo-700" : "border-slate-200 text-slate-600")}>{l}</button>
                    ))}
                  </div>
                  <div className="flex gap-1 px-3 pb-1">
                    <button disabled={first} onClick={() => onMove(-1)} className="flex-1 rounded border border-slate-200 px-1 py-0.5 text-xs text-slate-600 disabled:opacity-40">← Move</button>
                    <button disabled={last} onClick={() => onMove(1)} className="flex-1 rounded border border-slate-200 px-1 py-0.5 text-xs text-slate-600 disabled:opacity-40">Move →</button>
                  </div>
                  <div className="my-1 border-t border-slate-100" />
                  <MenuItem onClick={onRemove} danger>✕ Remove from board</MenuItem>
                </div>
              )}
            </div>
          </div>
        )}
        {ds?.locked && <button onClick={onRemove} className="text-xs text-slate-400 hover:text-rose-600" title="Remove">✕</button>}
      </header>
      <div className="flex-1 p-3">
        {loading || !ds ? (
          <div className="flex items-center justify-center text-sm text-slate-400" style={{ height }}>{loading ? "Loading…" : "Not available for this agency"}</div>
        ) : ds.locked ? (
          <LockedChart height={height} isOwner={isOwner} />
        ) : empty ? (
          <div className="flex items-center justify-center text-sm text-slate-400" style={{ height }}>No data for this range yet.</div>
        ) : type === "table" ? (
          <DataTable ds={ds} height={height} />
        ) : (
          <EChart ref={chartRef} option={option} height={height} />
        )}
      </div>
    </section>
  );
}

const MenuItem = ({ children, onClick, danger }) => (
  <button onClick={onClick} className={cx("block w-full px-3 py-1.5 text-left hover:bg-slate-50", danger ? "text-rose-600" : "text-slate-700")}>{children}</button>
);

function LockedChart({ height, isOwner }) {
  return (
    <div className="relative flex items-center justify-center overflow-hidden rounded-lg" style={{ height }}>
      <div className="absolute inset-0 flex items-end gap-2 px-6 pb-6 opacity-25 blur-[2px]">
        {[40, 65, 50, 80, 60, 90, 70].map((h, i) => <div key={i} className="flex-1 rounded-t bg-indigo-400" style={{ height: `${h}%` }} />)}
      </div>
      <div className="relative rounded-xl bg-white/90 px-5 py-4 text-center shadow">
        <div className="text-xl">🔒</div>
        <div className="text-sm font-semibold text-slate-800">Advanced analytics</div>
        <div className="mt-0.5 text-xs text-slate-500">Included in Gold and Diamond</div>
        {isOwner && <Link to="/owner/billing" className="mt-2 inline-block rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700">Upgrade</Link>}
      </div>
    </div>
  );
}

function DataTable({ ds, height }) {
  const { header, rows } = toRows(ds);
  const unitOf = (ci) => (ds.kind === "parts" && ci === 2 ? "%" : ci === 0 ? null : ds.unit);
  return (
    <div className="overflow-auto rounded-lg border border-slate-100" style={{ maxHeight: height }}>
      <table className="min-w-full text-xs">
        <thead className="sticky top-0 bg-slate-50">
          <tr>{header.map((h, i) => <th key={i} className={cx("px-3 py-2 font-semibold text-slate-600", i ? "text-right" : "text-left")}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr key={ri} className="border-t border-slate-100 hover:bg-indigo-50/40">
              {r.map((v, ci) => <td key={ci} className={cx("px-3 py-1.5", ci ? "text-right tabular-nums" : "font-medium text-slate-700")}>{ci && v !== "" ? fmt(v, unitOf(ci)) : v}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- add a chart
function AddChart({ open, onClose, datasets, onAdd }) {
  const [key, setKey] = useState("");
  const [type, setType] = useState("");
  const [size, setSize] = useState("half");
  const ds = datasets.find((d) => d.key === key);
  const types = ds?.data ? typesFor(ds) : [];
  useEffect(() => {
    if (types.length && !types.includes(type)) setType(types[0]);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = useMemo(() => (ds?.data && type && type !== "table" ? buildOption(ds, type) : null), [ds, type]);

  return (
    <Modal open={open} wide title="Add a chart to your board" onClose={onClose} footer={<Button disabled={!ds || ds.locked || !type} onClick={() => onAdd({ ds: key, type, size })}>Add to board</Button>}>
      <div className="grid gap-4 md:grid-cols-5">
        <div className="space-y-1 md:col-span-2">
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">1. Pick the data</div>
          {datasets.map((d) => (
            <button key={d.key} onClick={() => setKey(d.key)} className={cx("flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-sm", key === d.key ? "border-indigo-500 bg-indigo-50" : "border-slate-200 hover:border-indigo-300", d.locked && "opacity-60")}>
              <span>{d.title}</span>
              {d.locked && <span title="Gold and Diamond">🔒</span>}
            </button>
          ))}
        </div>
        <div className="md:col-span-3">
          <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">2. Pick the chart</div>
          {ds?.locked ? (
            <LockedChart height={260} isOwner />
          ) : ds ? (
            <>
              <div className="mb-3 flex flex-wrap gap-1.5">
                {types.map((t) => (
                  <button key={t} onClick={() => setType(t)} className={cx("rounded-full border px-3 py-1 text-xs font-medium", type === t ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 text-slate-600 hover:border-indigo-400")}>{CHART_TYPES[t]}</button>
                ))}
              </div>
              <div className="rounded-lg border border-slate-100 p-2">
                {type === "table" ? <DataTable ds={ds} height={260} /> : preview && <EChart option={preview} height={260} />}
              </div>
              <div className="mt-3 flex items-center gap-2 text-sm">
                <span className="text-slate-500">Width:</span>
                {[["third", "One third"], ["half", "Half"], ["twoThirds", "Two thirds"], ["full", "Full width"]].map(([s, l]) => (
                  <button key={s} onClick={() => setSize(s)} className={cx("rounded border px-2 py-0.5 text-xs", size === s ? "border-indigo-500 bg-indigo-50 text-indigo-700" : "border-slate-200")}>{l}</button>
                ))}
              </div>
            </>
          ) : (
            <p className="text-sm text-slate-500">Choose what to chart on the left.</p>
          )}
        </div>
      </div>
    </Modal>
  );
}
