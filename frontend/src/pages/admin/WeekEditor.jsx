import { useEffect, useMemo, useState } from "react";
import { post } from "../../api";
import { Alert, Button, Card, Select, cx, useAction, useApi } from "../../components/ui";
import { downloadCsv, printTable } from "../../components/exporters";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const hhmm = (t) => String(t || "").slice(0, 5);
const k = (d, p) => `${d}-${p}`;

/** Spreadsheet-style weekly timetable for one class: pick the subject and teacher straight in each cell,
 *  split days between teachers, copy a day, then save the whole week at once. Nothing is saved until
 *  "Save week"; clashes (teacher already in another class) show in red before you save. */
export default function WeekEditor({ sec, secLabel, sections = [], periods, days, subjects, teachers, pairs, tv, onSaved }) {
  const [entries, reload] = useApi(sec ? `timetable?section=${sec}` : null, [sec, tv]);
  const [all] = useApi("timetable", [tv]); // every class: to show clashes live
  const [avail] = useApi("timetable/availability", [tv]);
  const [drag, setDrag] = useState(null);
  const offOn = useMemo(() => Object.fromEntries((avail || []).map((a) => [a.id, new Set(a.off_days)])), [avail]);
  const runs = (p, d) => !p.days?.length || p.days.includes(d);
  const [draft, setDraft] = useState({});
  const [serverErr, setServerErr] = useState({});
  const [notify, setNotify] = useState(true);
  const [msg, setMsg] = useState("");
  const { busy, error, run } = useAction();

  const saved = useMemo(() => Object.fromEntries((entries || []).map((e) => [k(e.weekday, e.period), { subject: e.subject, teacher: e.teacher, room: e.room || "", locked: !!e.locked }])), [entries]);
  useEffect(() => { setDraft(saved); setServerErr({}); }, [saved]);

  const lectures = periods.filter((p) => !p.is_break);
  const active = teachers.filter((t) => t.status !== "DISABLED");
  const tName = Object.fromEntries(teachers.map((t) => [t.id, t.full_name]));
  const teacherFor = (subject) => pairs.find((p) => p.subject === Number(subject))?.teacher;
  const busyAt = useMemo(() => {
    const m = {};
    (all || []).filter((e) => e.section !== Number(sec)).forEach((e) => { m[`${e.weekday}-${e.period}-${e.teacher}`] = e.section_label; });
    return m;
  }, [all, sec]);

  const same = (a, b) => (!a && !b) || (a && b && Number(a.subject) === Number(b.subject) && Number(a.teacher) === Number(b.teacher) && (a.room || "") === (b.room || "") && !!a.locked === !!b.locked);
  const changed = [...new Set([...Object.keys(saved), ...Object.keys(draft)])].filter((x) => !same(saved[x], draft[x]));
  const clashOf = (d, p) => {
    const c = draft[k(d, p)];
    if (!c?.teacher) return null;
    if (busyAt[`${d}-${p}-${Number(c.teacher)}`]) return `${tName[c.teacher]} is in ${busyAt[`${d}-${p}-${Number(c.teacher)}`]} now`;
    if (offOn[Number(c.teacher)]?.has(d)) return `${tName[c.teacher]} is off on ${DAYS[d]}s`;
    return null;
  };
  const swap = (a, b) => setDraft((x) => {
    const out = { ...x };
    const ca = x[a], cb = x[b];
    if (cb) out[a] = { ...cb }; else delete out[a];
    if (ca) out[b] = { ...ca }; else delete out[b];
    return out;
  });
  // summary: lectures per subject (vs the weekly target) and per teacher
  const perSubject = {}, perTeacher = {};
  Object.values(draft).forEach((c) => { if (c?.subject) perSubject[c.subject] = (perSubject[c.subject] || 0) + 1; if (c?.teacher) perTeacher[c.teacher] = (perTeacher[c.teacher] || 0) + 1; });
  const sName = Object.fromEntries(subjects.map((s) => [s.id, s.name]));
  const exportRows = () => [["Period", ...days.map((d) => DAYS[d])], ...periods.map((p) => [`${p.name} ${hhmm(p.starts_at)}-${hhmm(p.ends_at)}`,
    ...days.map((d) => (p.is_break ? "Break" : !runs(p, d) ? "" : draft[k(d, p.id)] ? `${sName[draft[k(d, p.id)].subject] || ""}\n${tName[draft[k(d, p.id)].teacher] || ""}${draft[k(d, p.id)].room ? ` · ${draft[k(d, p.id)].room}` : ""}` : ""))])];
  const copyFrom = useAction();
  const incomplete = Object.entries(draft).filter(([, c]) => c && (!c.subject || !c.teacher)).length;
  const clashes = days.flatMap((d) => lectures.map((p) => clashOf(d, p.id))).filter(Boolean).length;

  const setCell = (d, p, patchv) => {
    setDraft((x) => {
      const cur = x[k(d, p)] || { subject: "", teacher: "", room: "" };
      const next = { ...cur, ...patchv };
      if (patchv.subject !== undefined && !cur.teacher && teacherFor(patchv.subject)) next.teacher = teacherFor(patchv.subject);
      const out = { ...x };
      if (!next.subject && !next.teacher) delete out[k(d, p)];
      else out[k(d, p)] = next;
      return out;
    });
    setMsg("");
  };
  const copyDay = (from, to) => setDraft((x) => {
    const out = { ...x };
    lectures.forEach((p) => { if (x[k(from, p.id)]) out[k(to, p.id)] = { ...x[k(from, p.id)] }; else delete out[k(to, p.id)]; });
    return out;
  });
  const clearDay = (d) => setDraft((x) => { const out = { ...x }; lectures.forEach((p) => delete out[k(d, p.id)]); return out; });
  const fillRow = (p) => setDraft((x) => {
    const src = days.map((d) => x[k(d, p)]).find((c) => c?.subject && c?.teacher);
    if (!src) return x;
    const out = { ...x };
    days.forEach((d) => { if (!out[k(d, p)]) out[k(d, p)] = { ...src }; });
    return out;
  });

  const save = () => run(async () => {
    setServerErr({});
    const cells = Object.entries(draft).filter(([, c]) => c?.subject && c?.teacher).map(([key, c]) => {
      const [weekday, period] = key.split("-").map(Number);
      return { weekday, period, subject: Number(c.subject), teacher: Number(c.teacher), room: c.room || "", locked: !!c.locked };
    });
    try {
      const r = await post("timetable/week", { section: Number(sec), cells, notify });
      setMsg(r.changed ? `Saved ${r.changed} change${r.changed > 1 ? "s" : ""}.${notify ? " Students and teachers were notified." : ""}` : "No changes.");
      reload();
      onSaved?.();
    } catch (e) {
      if (e.data?.cells) setServerErr(e.data.cells);
      throw e;
    }
  });

  if (!lectures.length) return <Card>Add the bell schedule first (the <b>Bell schedule</b> tab).</Card>;
  return (
    <>
      <SplitDays days={days} lectures={lectures} subjects={subjects} teachers={active} teacherFor={teacherFor}
        onApply={(rows) => { setDraft((x) => { const out = { ...x }; rows.forEach((r) => { out[k(r.weekday, r.period)] = { subject: r.subject, teacher: r.teacher, room: x[k(r.weekday, r.period)]?.room || "" }; }); return out; }); setMsg(""); }} />

      <div className="sticky top-0 z-10 mb-2 flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white/95 p-2 backdrop-blur">
        <Button disabled={busy || !changed.length || incomplete > 0} onClick={save}>💾 Save week{changed.length ? ` (${changed.length} change${changed.length > 1 ? "s" : ""})` : ""}</Button>
        <Button variant="secondary" disabled={busy || !changed.length} onClick={() => { setDraft(saved); setServerErr({}); setMsg(""); }}>Discard changes</Button>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> Notify students & teachers</label>
        <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm" value="" disabled={copyFrom.busy}
          title="Same subjects in the same periods, taught by this class's own subject teachers"
          onChange={(e) => { const from = e.target.value; if (!from) return; const label = sections.find((s) => String(s.id) === from)?.label;
            if (!confirm(`Copy ${label}'s week into ${secLabel}? Unlocked lectures of ${secLabel} are replaced; ${secLabel}'s own subject teachers teach them.`)) return;
            copyFrom.run(async () => { const r = await post("timetable/copy", { from_section: Number(from), section: Number(sec), notify }); setMsg(`Copied ${r.placed} lectures from ${label}.${r.skipped.length ? ` Left empty: ${r.skipped.slice(0, 6).join("; ")}${r.skipped.length > 6 ? " …" : ""}` : ""}`); reload(); onSaved?.(); }); }}>
          <option value="">⧉ Copy week from class…</option>
          {sections.filter((s) => String(s.id) !== String(sec)).map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
        <Button size="sm" variant="secondary" onClick={() => printTable(`Timetable · ${secLabel}`, "Weekly timetable", exportRows())}>🖨 Print</Button>
        <Button size="sm" variant="secondary" onClick={() => downloadCsv(`timetable-${secLabel}.csv`, exportRows())}>⬇ Excel (CSV)</Button>
        <span className="ml-auto text-xs text-slate-500">
          {incomplete > 0 && <span className="mr-2 font-medium text-amber-700">{incomplete} cell{incomplete > 1 ? "s" : ""} need a subject and a teacher</span>}
          {clashes > 0 && <span className="font-medium text-rose-700">{clashes} clash{clashes > 1 ? "es" : ""} (teacher busy in another class)</span>}
          {!incomplete && !clashes && (changed.length ? "Unsaved changes are highlighted in yellow." : "Click a cell's lists to edit. Nothing is saved until “Save week”.")}
        </span>
      </div>
      <Alert>{error || copyFrom.error}</Alert>
      {msg && <div className="mb-2"><Alert tone="ok">{msg}</Alert></div>}
      <p className="mb-2 text-xs text-slate-500">Tip: drag a lecture onto another cell to swap them. 🔒 locks a lecture so automatic filling, Rebuild and Copy never change it.</p>

      <Card pad={false}>
        <div className="overflow-x-auto">
          <table className="min-w-full border-collapse text-sm">
            <thead>
              <tr className="bg-slate-50 text-xs text-slate-500">
                <th className="w-32 px-3 py-2 text-left uppercase tracking-wide">Period</th>
                {days.map((d) => (
                  <th key={d} className="min-w-44 px-2 py-2 text-left">
                    <div className="font-semibold uppercase tracking-wide">{DAYS[d]}</div>
                    <div className="mt-1 flex gap-1 font-normal normal-case">
                      <select className="rounded border border-slate-200 bg-white px-1 py-0.5 text-[11px]" value="" onChange={(e) => e.target.value !== "" && copyDay(Number(e.target.value), d)} title="Make this day the same as another day">
                        <option value="">Copy from…</option>
                        {days.filter((x) => x !== d).map((x) => <option key={x} value={x}>{DAYS[x]}</option>)}
                      </select>
                      <button type="button" className="rounded px-1 text-[11px] text-slate-500 hover:bg-rose-50 hover:text-rose-700" onClick={() => clearDay(d)}>Clear</button>
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {periods.map((p) => (
                <tr key={p.id} className="border-t border-slate-100">
                  <td className="px-3 py-2 align-top">
                    <div className="font-medium">{p.name}</div>
                    <div className="text-xs text-slate-500">{hhmm(p.starts_at)}–{hhmm(p.ends_at)}</div>
                    {!p.is_break && <button type="button" className="mt-1 text-[11px] text-indigo-600 hover:underline" onClick={() => fillRow(p.id)} title="Copy the first filled cell of this row into the empty days">Fill empty days →</button>}
                  </td>
                  {days.map((d) => {
                    if (p.is_break) return <td key={d} className="bg-slate-50 px-2 py-2 text-center text-xs text-slate-400">Break</td>;
                    if (!runs(p, d)) return <td key={d} className="bg-slate-50 px-2 py-2 text-center text-xs text-slate-400" title={`${p.name} does not run on ${DAYS[d]} (Bell schedule)`}>No {p.name.toLowerCase()} on {DAYS[d].slice(0, 3)}</td>;
                    const key = k(d, p.id);
                    const c = draft[key] || { subject: "", teacher: "", room: "" };
                    const clash = clashOf(d, p.id);
                    const err = serverErr[key];
                    const dirty = !same(saved[key], draft[key]);
                    return (
                      <td key={d} className="px-1.5 py-1.5 align-top"
                        onDragOver={(e) => { if (drag && drag !== key) e.preventDefault(); }}
                        onDrop={(e) => { e.preventDefault(); if (drag && drag !== key && !draft[key]?.locked) swap(drag, key); setDrag(null); }}>
                        <div draggable={!!c.subject && !c.locked} onDragStart={() => setDrag(key)} onDragEnd={() => setDrag(null)}
                          className={cx("space-y-1 rounded-lg border p-1.5", drag === key && "opacity-40", c.subject && !c.locked && "cursor-grab",
                          clash || err ? "border-rose-400 bg-rose-50" : dirty ? "border-amber-300 bg-amber-50" : c.subject ? "border-indigo-200 bg-indigo-50/60" : "border-dashed border-slate-200")}>
                          <select className="w-full rounded border border-slate-200 bg-white px-1 py-0.5 text-xs font-semibold" value={c.subject || ""} onChange={(e) => setCell(d, p.id, { subject: e.target.value ? Number(e.target.value) : "" })}>
                            <option value="">— subject —</option>
                            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                          </select>
                          <select className="w-full rounded border border-slate-200 bg-white px-1 py-0.5 text-xs" value={c.teacher || ""} onChange={(e) => setCell(d, p.id, { teacher: e.target.value ? Number(e.target.value) : "" })}>
                            <option value="">— teacher —</option>
                            {active.map((t) => {
                              const b = busyAt[`${d}-${p.id}-${t.id}`];
                              return <option key={t.id} value={t.id}>{t.full_name}{b ? ` (busy: ${b})` : offOn[t.id]?.has(d) ? " (day off)" : ""}</option>;
                            })}
                          </select>
                          {(c.subject || c.teacher) && (
                            <div className="flex items-center gap-1">
                              <button type="button" title={c.locked ? "Locked: automatic filling, Rebuild and Copy keep it. Click to unlock." : "Lock this lecture"}
                                className={cx("rounded px-1 text-xs", c.locked ? "bg-slate-700 text-white" : "text-slate-400 hover:bg-slate-100")} onClick={() => setCell(d, p.id, { locked: !c.locked })}>{c.locked ? "🔒" : "🔓"}</button>
                              <input className="w-full rounded border border-slate-200 bg-white px-1 py-0.5 text-[11px]" placeholder="Room" value={c.room || ""} onChange={(e) => setCell(d, p.id, { room: e.target.value })} />
                              <button type="button" title="Empty this cell" className="rounded px-1 text-xs text-slate-400 hover:bg-rose-100 hover:text-rose-700" onClick={() => setCell(d, p.id, { subject: "", teacher: "", room: "" })}>✕</button>
                            </div>
                          )}
                          {clash && <div className="text-[11px] font-medium text-rose-700">{clash}</div>}
                          {err && !clash && <div className="text-[11px] font-medium text-rose-700">{err}</div>}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <Card title="Lectures per subject (this week)">
          {!Object.keys(perSubject).length && !pairs.length ? <p className="text-sm text-slate-500">Nothing placed yet.</p> : (
            <ul className="space-y-1.5 text-sm">
              {[...new Set([...pairs.map((p) => p.subject), ...Object.keys(perSubject).map(Number)])].map((sid) => {
                const target = pairs.find((p) => p.subject === sid)?.lessons_per_week;
                const n = perSubject[sid] || 0;
                const pct = Math.min(100, target ? (n / target) * 100 : n * 10);
                return (
                  <li key={sid} className="flex items-center gap-2">
                    <span className="w-36 truncate">{sName[sid]}</span>
                    <span className="h-2 flex-1 rounded bg-slate-100"><span className={cx("block h-2 rounded", target && n > target ? "bg-rose-500" : target && n === target ? "bg-emerald-500" : "bg-indigo-500")} style={{ width: `${pct}%` }} /></span>
                    <span className={cx("w-20 text-right text-xs", target && n !== target ? "font-semibold text-amber-700" : "text-slate-600")}>{n}{target ? ` / ${target}` : ""}</span>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-2 text-xs text-slate-500">Set weekly targets in Classes & subjects → Subjects & teachers.</p>
        </Card>
        <Card title="Teachers in this class">
          <ul className="space-y-1 text-sm">
            {Object.entries(perTeacher).sort((a, b) => b[1] - a[1]).map(([tid, n]) => {
              const a = (avail || []).find((x) => x.id === Number(tid));
              return <li key={tid} className="flex justify-between"><span>{tName[tid]}</span><span className="text-xs text-slate-500">{n} here · {a ? `${a.lectures_week} a week in total` : ""}{a?.max_per_day ? ` · max ${a.max_per_day}/day` : ""}</span></li>;
            })}
            {!Object.keys(perTeacher).length && <li className="text-slate-500">Nobody yet.</li>}
          </ul>
        </Card>
      </div>
    </>
  );
}

/** "Days division": one period shared by several teachers across the week, e.g.
 *  Period 1 → Maths (Ali) Mon–Tue, English (Sara) Wed–Fri. */
function SplitDays({ days, lectures, subjects, teachers, teacherFor, onApply }) {
  const [open, setOpen] = useState(false);
  const [period, setPeriod] = useState("");
  const blank = () => ({ subject: "", teacher: "", days: [] });
  const [rowsv, setRows] = useState([blank(), blank()]);
  const pid = Number(period || lectures[0]?.id);
  const taken = (i) => new Set(rowsv.flatMap((r, j) => (j === i ? [] : r.days)));
  const ok = rowsv.some((r) => r.subject && r.teacher && r.days.length);
  if (!open)
    return (
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>➗ Split a period between teachers (by days)</Button>
        <span className="text-xs text-slate-500">e.g. Period 1: Maths with Ali on Mon–Tue, English with Sara on Wed–Fri.</span>
      </div>
    );
  return (
    <Card title="Split a period between teachers by days" className="mb-3" actions={<Button size="sm" variant="ghost" onClick={() => setOpen(false)}>Close</Button>}>
      <div className="mb-3 flex items-center gap-2 text-sm">
        <span>Period</span>
        <div className="w-48"><Select value={pid} onChange={(e) => setPeriod(e.target.value)} options={lectures.map((p) => ({ value: p.id, label: `${p.name} (${hhmm(p.starts_at)})` }))} /></div>
      </div>
      <div className="space-y-2">
        {rowsv.map((r, i) => {
          const other = taken(i);
          return (
            <div key={i} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 p-2">
              <div className="w-44"><Select value={r.subject} placeholder="Subject" onChange={(e) => { const s = Number(e.target.value) || ""; setRows(rowsv.map((x, j) => (j === i ? { ...x, subject: s, teacher: x.teacher || teacherFor(s) || "" } : x))); }} options={subjects.map((s) => ({ value: s.id, label: s.name }))} /></div>
              <div className="w-44"><Select value={r.teacher} placeholder="Teacher" onChange={(e) => setRows(rowsv.map((x, j) => (j === i ? { ...x, teacher: Number(e.target.value) || "" } : x)))} options={teachers.map((t) => ({ value: t.id, label: t.full_name }))} /></div>
              <div className="flex flex-wrap gap-1">
                {days.map((d) => {
                  const on = r.days.includes(d);
                  const dis = other.has(d);
                  return <button key={d} type="button" disabled={dis} onClick={() => setRows(rowsv.map((x, j) => (j === i ? { ...x, days: on ? x.days.filter((y) => y !== d) : [...x.days, d] } : x)))}
                    className={cx("rounded-full border px-2.5 py-1 text-xs", on ? "border-indigo-600 bg-indigo-600 text-white" : dis ? "border-slate-100 text-slate-300" : "border-slate-300 text-slate-600 hover:border-indigo-400")}>{DAYS[d].slice(0, 3)}</button>;
                })}
              </div>
              {rowsv.length > 1 && <button type="button" className="ml-auto text-xs text-slate-400 hover:text-rose-600" onClick={() => setRows(rowsv.filter((_, j) => j !== i))}>Remove</button>}
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex gap-2">
        <Button size="sm" variant="secondary" onClick={() => setRows([...rowsv, blank()])}>+ Another teacher</Button>
        <Button size="sm" disabled={!ok} onClick={() => {
          onApply(rowsv.filter((r) => r.subject && r.teacher).flatMap((r) => r.days.map((d) => ({ weekday: d, period: pid, subject: r.subject, teacher: r.teacher }))));
          setRows([blank(), blank()]);
          setOpen(false);
        }}>Put in the week</Button>
        <span className="self-center text-xs text-slate-500">Then press “Save week”.</span>
      </div>
    </Card>
  );
}
