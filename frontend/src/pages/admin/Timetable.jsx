import { useState } from "react";
import WeekEditor from "./WeekEditor";
import { downloadCsv, printTable } from "../../components/exporters";
import { useSearchParams } from "react-router-dom";
import { del, patch, post, put, rows } from "../../api";
import { Alert, Button, Card, Input, PageHeader, Select, Tabs, cx, useAction, useApi } from "../../components/ui";
import { useAttendance, useLive } from "../../session";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const hhmm = (t) => String(t || "").slice(0, 5);

/** The Admin builds the timetable: bell schedule (periods) + a weekday × period grid per class.
 *  Only registered teachers can be placed; a teacher cannot be in two classes at once. Every change
 *  notifies the class's students and the teachers involved (channels from Settings → Notifications). */
export default function Timetable() {
  const [tab, setTab] = useState("grid");
  return (
    <>
      <PageHeader title="Timetable" subtitle="Students and teachers see their own timetable at the top of their dashboard. Changes are announced to them automatically." />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "grid", label: "Weekly timetable (edit)" }, { value: "teacher", label: "Teacher view" }, { value: "bells", label: "Bell schedule" }]} />
      {tab === "grid" && <ClassGrid />}
      {tab === "teacher" && <TeacherGrid />}
      {tab === "bells" && <Bells />}
    </>
  );
}

function useBase() {
  const tv = useLive("timetable");
  const att = useAttendance();
  const [periods] = useApi("periods", [tv]);
  const [sections] = useApi("sections", [tv]);
  const [subjects] = useApi("subjects");
  const [teachers] = useApi("teachers?page_size=500");
  const days = (att.working_days || [0, 1, 2, 3, 4, 5]).slice().sort();
  return { tv, periods: periods || [], sections: sections || [], subjects: subjects || [], teachers: teachers ? rows(teachers) : [], days };
}

function SetupChecklist({ periods, sections, secObj, pairs, entries }) {
  const steps = [
    ["Bell schedule", periods.length > 0, "Bell schedule tab"],
    ["Class with sections", sections.length > 0, "Classes & subjects → Add class"],
    ["Class in-charge", Boolean(secObj?.incharge), "Classes & subjects → In-charge"],
    ["Subject teachers", (pairs || []).length > 0, "Classes & subjects → Subjects & teachers"],
    ["Timetable", (entries || []).length > 0, "Pick subjects & teachers in the grid, or Auto-fill"],
  ];
  return (
    <div className="mb-3 flex flex-wrap gap-2">
      {steps.map(([t, done, how], i) => (
        <span key={t} title={how} className={cx("rounded-full border px-3 py-1 text-xs", done ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800")}>
          {done ? "✓" : `${i + 1}.`} {t}{done ? "" : ` — ${how}`}
        </span>
      ))}
    </div>
  );
}

/** Automatic timetable: on/off (shared with Settings) and "Fill all classes now". */
function AutoBar({ onDone }) {
  const tv = useLive("settings", "timetable");
  const [cfg, reloadCfg] = useApi("attendance/settings", [tv]);
  const { busy, error, run } = useAction();
  const [msg, setMsg] = useState("");
  if (!cfg) return null;
  const on = cfg.auto_timetable;
  return (
    <div className={cx("mb-3 flex flex-wrap items-center gap-3 rounded-xl border p-3 text-sm", on ? "border-emerald-200 bg-emerald-50" : "border-slate-200 bg-white")}>
      <label className="flex items-center gap-2 font-medium">
        <input type="checkbox" checked={on} disabled={busy} onChange={(e) => run(async () => { await patch("attendance/settings", { auto_timetable: e.target.checked }); reloadCfg(); onDone?.(); })} />
        Automatic timetable {on ? "ON" : "OFF"}
      </label>
      <span className="flex-1 text-xs text-slate-600">
        {on ? "Empty periods fill themselves from each class's subject teachers whenever you set subject teachers, add a period or add a working day. Changing a subject's teacher moves its lectures to the new teacher. Your own edits are never overwritten."
          : "Nothing is filled automatically. Build each class's week by hand, or use the button."}
      </span>
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => run(async () => { const r = await post("timetable/autofill", { all: true }); setMsg(`${r.filled} lectures placed in ${r.classes} class${r.classes === 1 ? "" : "es"}${r.skipped ? `; ${r.skipped} periods still empty (no teacher free)` : ""}.`); onDone?.(); })}>
        ✨ Fill all classes now
      </Button>
      {(msg || error) && <div className="w-full"><Alert tone={error ? "error" : "ok"}>{error || msg}</Alert></div>}
    </div>
  );
}

function ClassGrid() {
  const { tv, periods, sections, subjects, teachers, days } = useBase();
  const [sp] = useSearchParams();
  const [section, setSection] = useState(sp.get("section") || "");
  const sec = section || sections[0]?.id || "";
  const [entries, reload] = useApi(sec ? `timetable?section=${sec}` : null, [sec, tv]);
  const [pairs] = useApi(sec ? `sections/${sec}/teachers` : null, [sec, tv]);
  const auto = useAction();
  const [autoMsg, setAutoMsg] = useState("");
  const secObj = sections.find((s) => s.id === Number(sec));

  if (!periods.length)
    return <><SetupChecklist periods={periods} sections={sections} /><Card>Add the bell schedule first (the <b>Bell schedule</b> tab): Period 1, Period 2, Break…</Card></>;
  return (
    <>
      <AutoBar onDone={reload} />
      <SetupChecklist periods={periods} sections={sections} secObj={secObj} pairs={pairs} entries={entries} />
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="w-56"><Select value={sec} onChange={(e) => setSection(e.target.value)} options={sections.map((s) => ({ value: s.id, label: s.label }))} /></div>
        {secObj && <span className="text-sm text-slate-500">Class in-charge: <b>{secObj.incharge_name || "not set"}</b></span>}
        {secObj && <span className="text-sm text-slate-500">· Subject teachers: {(pairs || []).length ? pairs.map((p) => `${p.subject_name} (${p.teacher_name})`).join(", ") : <a className="text-indigo-700 underline" href="/admin/classes">set them</a>}</span>}
        <div className="ml-auto flex gap-2">
          <Button size="sm" variant="secondary" disabled={auto.busy || !(pairs || []).length}
            onClick={() => auto.run(async () => { const r = await post("timetable/autofill", { section: Number(sec) }); setAutoMsg(`Auto-fill: ${r.filled} lectures placed${r.skipped ? `, ${r.skipped} periods left empty (teacher busy elsewhere)` : ""}.`); reload(); })}>
            ✨ Auto-fill empty periods
          </Button>
          {(entries || []).length > 0 && <Button size="sm" variant="ghost" disabled={auto.busy || !(pairs || []).length}
            onClick={() => confirm("Rebuild this class's whole timetable from its subject teachers? Existing cells are replaced.") && auto.run(async () => { const r = await post("timetable/autofill", { section: Number(sec), overwrite: true, notify: true }); setAutoMsg(`Rebuilt: ${r.filled} lectures placed; students and teachers notified.`); reload(); })}>
            Rebuild
          </Button>}
        </div>
      </div>
      {(autoMsg || auto.error) && <div className="mb-3"><Alert tone={auto.error ? "error" : "ok"}>{auto.error || autoMsg}</Alert></div>}
      <WeekEditor sec={sec} secLabel={secObj?.label || ""} sections={sections} periods={periods} days={days} subjects={subjects} teachers={teachers} pairs={pairs || []} tv={tv} onSaved={reload} />
    </>
  );
}

function TeacherGrid() {
  const { tv, periods, teachers, days } = useBase();
  const [teacher, setTeacher] = useState("");
  const tid = teacher || teachers[0]?.id || "";
  const [entries] = useApi(tid ? `timetable?teacher=${tid}` : null, [tid, tv]);
  const [avail, reloadAvail] = useApi("timetable/availability", [tv]);
  const cellOf = Object.fromEntries((entries || []).map((e) => [`${e.weekday}-${e.period}`, e]));
  const me = (avail || []).find((a) => a.id === Number(tid));
  const tLabel = teachers.find((t) => t.id === Number(tid))?.full_name || "";
  const { busy, error, run } = useAction();
  const [note, setNote] = useState("");
  const setAvail = (patchv) => run(async () => {
    const r = await put("timetable/availability", { teacher: Number(tid), off_days: me.off_days, max_per_day: me.max_per_day, ...patchv });
    setNote(r.lectures_on_off_days ? `${r.lectures_on_off_days} of ${tLabel}'s lectures fall on a day off now: they are marked red in the class timetables, please move them.` : "Saved.");
    reloadAvail();
  });
  const rowsOut = () => [["Period", ...days.map((d) => DAYS[d])], ...periods.map((p) => [`${p.name} ${hhmm(p.starts_at)}-${hhmm(p.ends_at)}`,
    ...days.map((d) => { const e = cellOf[`${d}-${p.id}`]; return p.is_break ? "Break" : e ? `${e.section_label}\n${e.subject_name}` : ""; })])];
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="w-64"><Select value={tid} onChange={(e) => setTeacher(e.target.value)} options={teachers.map((t) => ({ value: t.id, label: t.full_name }))} /></div>
        <Button size="sm" variant="secondary" onClick={() => printTable(`Timetable · ${tLabel}`, `${(entries || []).length} lectures a week`, rowsOut())}>🖨 Print</Button>
        <Button size="sm" variant="secondary" onClick={() => downloadCsv(`timetable-${tLabel}.csv`, rowsOut())}>⬇ Excel (CSV)</Button>
      </div>
      {me && (
        <Card title={`Availability · ${tLabel}`} className="mb-3">
          <div className="flex flex-wrap items-center gap-4 text-sm">
            <div className="flex items-center gap-1.5"><span className="text-slate-600">Days off:</span>
              {days.map((d) => { const off = me.off_days.includes(d); return <button key={d} type="button" disabled={busy} onClick={() => setAvail({ off_days: off ? me.off_days.filter((x) => x !== d) : [...me.off_days, d] })}
                className={cx("rounded-full border px-2.5 py-0.5 text-xs", off ? "border-rose-500 bg-rose-500 text-white" : "border-slate-300 text-slate-600")}>{DAYS[d].slice(0, 3)}</button>; })}
            </div>
            <label className="flex items-center gap-1.5"><span className="text-slate-600">Max lectures a day:</span>
              <select className="rounded border border-slate-300 px-1.5 py-0.5" value={me.max_per_day || ""} disabled={busy} onChange={(e) => setAvail({ max_per_day: e.target.value ? Number(e.target.value) : null })}>
                <option value="">No limit</option>{[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <span className="text-xs text-slate-500">{me.lectures_week} lectures a week · busiest day {me.busiest_day}</span>
          </div>
          <p className="mt-2 text-xs text-slate-500">Automatic filling, Copy and cover suggestions respect these. For part-time teachers or teachers with other duties.</p>
          {(note || error) && <div className="mt-2"><Alert tone={error ? "error" : "ok"}>{error || note}</Alert></div>}
        </Card>
      )}
      <Card pad={false}>
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><th className="px-3 py-2 text-left">Period</th>{days.map((d) => <th key={d} className="px-2 py-2 text-left">{DAYS[d]}</th>)}</tr></thead>
            <tbody>
              {periods.map((p) => (
                <tr key={p.id} className="border-t border-slate-100">
                  <td className="px-3 py-2"><div className="font-medium">{p.name}</div><div className="text-xs text-slate-500">{hhmm(p.starts_at)}–{hhmm(p.ends_at)}</div></td>
                  {days.map((d) => {
                    const e = cellOf[`${d}-${p.id}`];
                    if (!p.is_break && me?.off_days.includes(d) && !e) return <td key={d} className="bg-rose-50 px-2 py-2 text-xs text-rose-400">Day off</td>;
                    return <td key={d} className="px-2 py-2">{p.is_break ? <span className="text-xs text-slate-400">Break</span> : e ? <div className="rounded-md bg-emerald-50 px-2 py-1"><div className="font-semibold">{e.section_label}</div><div className="text-xs text-slate-600">{e.subject_name}</div></div> : <span className="text-xs text-slate-300">Free</span>}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <p className="mt-2 text-xs text-slate-500">{(entries || []).length} lectures a week.</p>
    </>
  );
}

function Bells() {
  const tv = useLive("timetable");
  const [periods, reload] = useApi("periods", [tv]);
  const blank = { number: "", name: "", starts_at: "", ends_at: "", is_break: false };
  const [f, setF] = useState(blank);
  const { busy, error, run } = useAction();
  const list = periods || [];
  return (
    <Card title="Bell schedule (same for every class)">
      <form className="mb-4 grid gap-2 sm:grid-cols-6" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("periods", { ...f, number: Number(f.number || list.length + 1), name: f.name || (f.is_break ? "Break" : `Period ${list.filter((p) => !p.is_break).length + 1}`) }); setF(blank); reload(); }); }}>
        <Input type="number" min="1" placeholder={`Order (${list.length + 1})`} value={f.number} onChange={(e) => setF({ ...f, number: e.target.value })} />
        <Input placeholder="Name, e.g. Period 1" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <Input type="time" value={f.starts_at} onChange={(e) => setF({ ...f, starts_at: e.target.value })} />
        <Input type="time" value={f.ends_at} onChange={(e) => setF({ ...f, ends_at: e.target.value })} />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_break} onChange={(e) => setF({ ...f, is_break: e.target.checked })} /> Break</label>
        <Button disabled={busy || !f.starts_at || !f.ends_at}>Add</Button>
      </form>
      <Alert>{error}</Alert>
      <table className="min-w-full text-sm">
        <thead><tr className="text-left text-xs uppercase tracking-wide text-slate-500"><th className="py-2">#</th><th>Name</th><th>Starts</th><th>Ends</th><th>Runs on (click a day to switch it off, e.g. short Friday)</th><th></th></tr></thead>
        <tbody>
          {list.map((p) => (
            <tr key={p.id} className={cx("border-t border-slate-100", p.is_break && "bg-slate-50 text-slate-500")}>
              <td className="py-2">{p.number}</td><td>{p.name}</td><td>{hhmm(p.starts_at)}</td><td>{hhmm(p.ends_at)}</td>
              <td>
                {p.is_break ? <span className="text-xs">every day</span> : (
                  <div className="flex flex-wrap gap-1">
                    {DAYS.map((name, d) => {
                      const on = !p.days?.length || p.days.includes(d);
                      return <button key={d} type="button" disabled={busy} title={on ? `Runs on ${name}` : `Not on ${name}`}
                        onClick={() => { const cur = p.days?.length ? p.days : [0, 1, 2, 3, 4, 5, 6]; const next = on ? cur.filter((x) => x !== d) : [...cur, d].sort();
                          if (!next.length) return;
                          if (on && !confirm(`${p.name} will not run on ${name}s. Its ${name} lectures are removed from every class. Continue?`)) return;
                          run(async () => (await patch(`periods/${p.id}`, { days: next.length === 7 ? [] : next }), reload())); }}
                        className={cx("rounded px-1.5 py-0.5 text-[11px]", on ? "bg-indigo-100 text-indigo-800" : "bg-slate-100 text-slate-400 line-through")}>{name.slice(0, 2)}</button>;
                    })}
                  </div>
                )}
              </td>
              <td className="text-right"><Button size="sm" variant="ghost" onClick={() => confirm(`Delete ${p.name}? Its lectures are removed from every class's timetable.`) && run(async () => (await del(`periods/${p.id}`), reload()))}>Delete</Button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
