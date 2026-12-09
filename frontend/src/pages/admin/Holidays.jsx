import { useMemo, useState } from "react";
import { post } from "../../api";
import { Alert, Button, Card, Field, Input, PageHeader, cx, date, today, useAction, useApi } from "../../components/ui";
import { useLive } from "../../session";

const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Holidays: one place to close the school for a day or a break. Attendance, timetables, registers,
 *  teacher tasks and every dashboard follow automatically; optionally announce it to everyone. */
export default function Holidays() {
  const live = useLive("settings");
  const year = new Date().getFullYear();
  const [list, reload] = useApi(`holidays?from=${year - 1}-01-01`, [live]);
  const [f, setF] = useState({ from_date: today(), to_date: today(), name: "", announce: true });
  const [month, setMonth] = useState(today().slice(0, 7));
  const { busy, error, run } = useAction();
  const byDate = useMemo(() => Object.fromEntries((list || []).map((h) => [h.date, h])), [list]);
  const groups = useMemo(() => {
    const g = {};
    (list || []).forEach((h) => { (g[h.name] = g[h.name] || []).push(h.date); });
    return Object.entries(g).map(([name, dates]) => ({ name, from: dates[0], to: dates[dates.length - 1], days: dates.length }))
      .sort((a, b) => a.from.localeCompare(b.from));
  }, [list]);

  // month calendar
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1);
  const lead = (first.getDay() + 6) % 7;
  const daysIn = new Date(y, m, 0).getDate();
  const cells = [...Array(lead).fill(null), ...Array.from({ length: daysIn }, (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`)];
  const shift = (n) => { const d = new Date(y, m - 1 + n, 1); setMonth(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`); };

  return (
    <>
      <PageHeader title="Holidays" subtitle="Mark a day or a break as a holiday. No attendance is due, registers close, and every dashboard shows it — for teachers, parents and students." />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Add a holiday">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("holidays", f); setF({ ...f, name: "" }); reload(); }); }}>
            <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Eid ul Adha, Winter break" /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="From"><Input type="date" value={f.from_date} onChange={(e) => setF({ ...f, from_date: e.target.value, to_date: e.target.value > f.to_date ? e.target.value : f.to_date })} /></Field>
              <Field label="To"><Input type="date" min={f.from_date} value={f.to_date} onChange={(e) => setF({ ...f, to_date: e.target.value })} /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.announce} onChange={(e) => setF({ ...f, announce: e.target.checked })} /> Announce to all parents, teachers and students</label>
            <Alert>{error}</Alert>
            <Button disabled={busy || !f.name}>Add holiday</Button>
          </form>
        </Card>
        <Card title={new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" })} className="lg:col-span-2"
          actions={<div className="flex gap-1"><Button size="sm" variant="secondary" onClick={() => shift(-1)}>←</Button><Button size="sm" variant="secondary" onClick={() => shift(1)}>→</Button></div>}>
          <div className="grid grid-cols-7 gap-1 text-center text-xs">
            {DOW.map((d) => <div key={d} className="py-1 font-semibold text-slate-500">{d}</div>)}
            {cells.map((c, i) => c ? (
              <div key={c} title={byDate[c]?.name || ""} className={cx("min-h-14 rounded-lg border p-1 text-left", byDate[c] ? "border-rose-200 bg-rose-50" : "border-slate-100", c === today() && "ring-2 ring-indigo-400")}>
                <div className="font-semibold text-slate-700">{Number(c.slice(8))}</div>
                {byDate[c] && <div className="truncate text-[10px] font-medium text-rose-700">🎉 {byDate[c].name}</div>}
              </div>
            ) : <div key={`x${i}`} />)}
          </div>
        </Card>
      </div>
      <Card title="All holidays" className="mt-4" pad={false}>
        {!groups.length ? <p className="p-4 text-sm text-slate-500">No holidays yet.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {groups.map((g) => (
              <li key={g.name + g.from} className="flex items-center gap-3 px-4 py-2">
                <span className="text-lg">🎉</span>
                <span className="flex-1"><b>{g.name}</b> · {date(g.from)}{g.days > 1 ? ` – ${date(g.to)} (${g.days} days)` : ""}</span>
                {g.to >= today() && <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs text-indigo-700">{g.from <= today() ? "Today" : "Upcoming"}</span>}
                <Button size="sm" variant="ghost" onClick={() => confirm(`Remove "${g.name}"? Those days become school days again.`) && run(async () => { await post("holidays/remove", { name: g.name }); reload(); })}>Remove</Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

