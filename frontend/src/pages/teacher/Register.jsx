import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { post, qs } from "../../api";
import { Alert, Button, Field, Input, Modal, PageHeader, Select, cx, dateTime, useAction, useApi } from "../../components/ui";
import { useLive, useSession } from "../../session";

const MARK = {
  PRESENT: { t: "✓", c: "bg-emerald-100 text-emerald-700", l: "Present" },
  LATE: { t: "L", c: "bg-amber-100 text-amber-800", l: "Late" },
  HALF_DAY: { t: "½", c: "bg-yellow-100 text-yellow-800", l: "Half day" },
  LEAVE: { t: "Lv", c: "bg-sky-100 text-sky-800", l: "Leave" },
  ABSENT: { t: "✗", c: "bg-rose-100 text-rose-700", l: "Absent" },
};
const PRESENTISH = ["PRESENT", "LATE", "HALF_DAY"];
const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const monthShift = (m, d) => { const [y, mo] = m.split("-").map(Number); const x = new Date(y, mo - 1 + d, 1); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`; };
const monthLabel = (m) => new Date(`${m}-01T00:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" });
const dayOfWeek = (iso) => (new Date(`${iso}T00:00`).getDay() + 6) % 7;

/** The class register as a sheet: students down, school days across. Only today's column can be
 *  filled in: "Mark all present" in one click, untick the absentees (L = late), then submit. Submitting
 *  sends it to the Admin and locks it; earlier days are view-only (corrections need the Admin). */
export default function Register({ readOnly = false }) {
  const { section } = useParams();
  const [sp] = useSearchParams();
  const period = sp.get("period") || "";
  const { user } = useSession();
  const live = useLive("attendance", "settings", "timetable");
  const [month, setMonth] = useState(sp.get("date") ? sp.get("date").slice(0, 7) : null);
  const [reg, reload, err] = useApi(`attendance/register${qs({ section, period, month: month || "" })}`, [month, period, live]);
  const [marks, setMarks] = useState({}); // today's column: {enrollment: status}
  const [touched, setTouched] = useState(false);
  const [fix, setFix] = useState(null);
  const [done, setDone] = useState("");
  const { busy, error, run } = useAction();
  const today = readOnly ? null : reg?.editable_date;

  // Today's column starts from what is already there (device punches) or empty; live refreshes keep your ticks.
  useEffect(() => {
    if (!reg?.rows || touched) return;
    setMarks(Object.fromEntries(reg.rows.map((r) => [r.enrollment, r.cells[reg.today]?.s || null])));
  }, [reg, touched]);

  const counts = useMemo(() => Object.values(marks).reduce((a, s) => ({ ...a, [s || "NONE"]: (a[s || "NONE"] || 0) + 1 }), {}), [marks]);
  if (!reg?.rows) return <PageHeader title="Attendance register" subtitle={err || "Loading…"} />;
  const set = (e, s) => { setTouched(true); setMarks({ ...marks, [e]: s }); };
  const markAll = (s) => { setTouched(true); setMarks(Object.fromEntries(reg.rows.map((r) => [r.enrollment, s]))); };
  const allPresent = reg.rows.length > 0 && reg.rows.every((r) => PRESENTISH.includes(marks[r.enrollment]));
  const unmarked = counts.NONE || 0;
  const sub = reg.submissions[reg.today];
  const submit = () =>
    run(async () => {
      await post("attendance/sheet", { section, period: period || null, entries: reg.rows.map((r) => ({ enrollment: r.enrollment, status: marks[r.enrollment] || "ABSENT" })) });
      setTouched(false);
      setDone("Sent to the Admin. It is already showing on the Admin's attendance page, and today's register is now locked.");
      reload();
    });

  return (
    <>
      <PageHeader
        title={`Register · ${reg.label}${reg.period_name ? ` · ${reg.period_name}` : ""}`}
        subtitle={readOnly ? "Read-only view of the class register." : today ? "Click “Mark all present”, untick anyone absent (L = late), then submit to the Admin. Past days are locked." : reg.not_editable_reason || "Read-only"}
        actions={<div className="flex items-center gap-1">
          <Button size="sm" variant="secondary" onClick={() => setMonth(monthShift(reg.month, -1))}>←</Button>
          <span className="min-w-36 text-center text-sm font-medium">{monthLabel(reg.month)}</span>
          <Button size="sm" variant="secondary" onClick={() => setMonth(monthShift(reg.month, 1))}>→</Button>
          {month && <Button size="sm" variant="ghost" onClick={() => setMonth(null)}>This month</Button>}
        </div>}
      />
      {sub && <div className="mb-3"><Alert tone="ok">🔒 Today's register was submitted to the Admin{sub.by ? ` by ${sub.by}` : ""} at {dateTime(sub.at)} · {sub.present}/{sub.students} present. {reg.can_correct && user?.role === "TEACHER" && !readOnly ? "Click a mark to request a correction." : ""}</Alert></div>}
      {reg.method === "BIOMETRIC" && <div className="mb-3"><Alert tone="info">🖐 Attendance comes from the biometric devices. Cells marked 🖐 were punched in at the gate.</Alert></div>}

      {today && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 p-3">
          <Button onClick={() => markAll("PRESENT")}>✓ Mark all present</Button>
          <Button variant="secondary" onClick={() => markAll(null)}>Clear</Button>
          <span className="text-sm text-slate-600">Then untick anyone who is absent.</span>
          <span className="ml-auto text-sm">
            <b className="text-emerald-700">{(counts.PRESENT || 0) + (counts.HALF_DAY || 0) + (counts.LATE || 0)} present</b>
            {counts.LATE ? <> · <b className="text-amber-700">{counts.LATE} late</b></> : null}
            {unmarked ? <> · <b className="text-rose-700">{unmarked} absent</b></> : null}
          </span>
        </div>
      )}

      <div className="overflow-auto rounded-xl border border-slate-200 bg-white shadow-sm" style={{ maxHeight: "68vh" }}>
        <table className="border-separate border-spacing-0 text-sm">
          <thead className="sticky top-0 z-20 bg-slate-50">
            <tr>
              <th className="sticky left-0 z-30 border-b border-r border-slate-200 bg-slate-50 px-2 py-2 text-left text-xs text-slate-500">Roll</th>
              <th className="sticky left-12 z-30 min-w-44 border-b border-r border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs text-slate-500">Student</th>
              {reg.days.map((d) => {
                const isToday = d === reg.today;
                return (
                  <th key={d} className={cx("min-w-11 border-b border-slate-200 px-1 py-1 text-center text-[11px] font-medium", isToday ? "bg-indigo-600 text-white" : "text-slate-500", reg.submissions[d] && !isToday && "bg-emerald-50")}>
                    <div>{DOW[dayOfWeek(d)]}</div><div className="text-sm font-semibold">{Number(d.slice(8))}</div>
                    {isToday && today && (
                      <label className="mt-0.5 flex cursor-pointer items-center justify-center gap-0.5 text-[10px]" title="Mark everyone present">
                        <input type="checkbox" checked={allPresent} onChange={(e) => markAll(e.target.checked ? "PRESENT" : null)} /> all
                      </label>
                    )}
                  </th>
                );
              })}
              <th className="border-b border-l border-slate-200 px-2 py-2 text-xs text-slate-500">%</th>
            </tr>
          </thead>
          <tbody>
            {reg.rows.map((r) => {
              const marked = Object.values(r.cells);
              const pct = marked.length ? Math.round((100 * marked.filter((c) => PRESENTISH.includes(c.s)).length) / marked.length) : null;
              return (
                <tr key={r.enrollment} className="hover:bg-indigo-50/30">
                  <td className="sticky left-0 z-10 border-b border-r border-slate-100 bg-white px-2 py-1 text-xs tabular-nums text-slate-500">{r.roll_number}</td>
                  <td className="sticky left-12 z-10 border-b border-r border-slate-100 bg-white px-3 py-1 font-medium">{r.student}</td>
                  {reg.days.map((d) => {
                    const isToday = d === reg.today;
                    if (isToday && today) {
                      const s = marks[r.enrollment];
                      const present = PRESENTISH.includes(s);
                      return (
                        <td key={d} className={cx("border-b border-slate-100 px-1 py-1 text-center", present ? "bg-emerald-50" : "bg-indigo-50/60")}>
                          <div className="flex items-center justify-center gap-0.5">
                            <input type="checkbox" className="h-5 w-5 cursor-pointer accent-emerald-600" checked={present} onChange={(e) => set(r.enrollment, e.target.checked ? "PRESENT" : null)} title={present ? "Present" : "Absent"} />
                            <button type="button" onClick={() => set(r.enrollment, s === "LATE" ? "PRESENT" : "LATE")} title="Late" className={cx("rounded px-1 text-[10px] font-bold", s === "LATE" ? "bg-amber-400 text-white" : "text-slate-300 hover:text-amber-600")}>L</button>
                            {r.cells[d]?.d && <span title={`Device punch ${r.cells[d]?.t || ""}`} className="text-[10px]">🖐</span>}
                          </div>
                        </td>
                      );
                    }
                    const c = r.cells[d];
                    const m = c && MARK[c.s];
                    const canFix = !readOnly && user?.role === "TEACHER" && reg.can_correct && c?.l && !reg.period;
                    return (
                      <td key={d} className={cx("border-b border-slate-100 px-1 py-1 text-center", isToday && "bg-indigo-50/40")}>
                        {m ? (
                          <button type="button" disabled={!canFix} onClick={() => setFix({ log: c.l, student: r.student, date: d, current: c.s, new_status: c.s === "ABSENT" ? "PRESENT" : "ABSENT", reason: "" })}
                            title={`${m.l}${c.d ? ` · device ${c.t || ""}` : ""}${canFix ? " · click to request a correction" : ""}`}
                            className={cx("inline-flex h-7 min-w-7 items-center justify-center rounded px-1 text-xs font-bold", m.c, canFix && "hover:ring-2 hover:ring-indigo-300")}>
                            {m.t}{c.d && <span className="ml-0.5 text-[9px]">🖐</span>}
                          </button>
                        ) : <span className="text-slate-200">·</span>}
                      </td>
                    );
                  })}
                  <td className={cx("border-b border-l border-slate-100 px-2 text-center text-xs tabular-nums", pct != null && pct < 75 ? "font-semibold text-rose-600" : "text-slate-500")}>{pct ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-500">
        {Object.entries(MARK).map(([k, m]) => <span key={k} className="inline-flex items-center gap-1"><span className={cx("inline-flex h-5 min-w-5 items-center justify-center rounded px-1 font-bold", m.c)}>{m.t}</span>{m.l}</span>)}
        <span>🖐 device punch</span>
        {Object.entries(reg.holidays || {}).map(([d, n]) => <span key={d} className="rounded bg-rose-50 px-1.5 text-rose-700">🎉 {Number(d.slice(8))}: {n} (no register)</span>)}
      </div>

      {today && (
        <div className="sticky bottom-0 mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3 shadow-lg">
          <span className="text-sm text-slate-600">{unmarked ? `${unmarked} unticked student${unmarked > 1 ? "s" : ""} will be marked absent.` : "Everyone is ticked."} After submitting, the register goes to the Admin and is locked.</span>
          <Button disabled={busy} onClick={() => confirm(`Submit today's register to the Admin?\n\n${(counts.PRESENT || 0) + (counts.HALF_DAY || 0) + (counts.LATE || 0)} present, ${unmarked} absent.\nAfter submitting it is locked.`) && submit()}>
            {busy ? "Submitting…" : "🔒 Submit to Admin"}
          </Button>
        </div>
      )}
      <div className="mt-3 space-y-2"><Alert>{error}</Alert>{done && <Alert tone="ok">{done} <Link to="/teacher" className="underline">Back to my classes</Link></Alert>}</div>

      <Modal open={!!fix} title={`Correction · ${fix?.student} · ${fix?.date}`} onClose={() => setFix(null)}
        footer={<Button disabled={busy || !fix?.reason} onClick={() => run(async () => { await post("attendance/corrections", { log: fix.log, new_status: fix.new_status, reason: fix.reason }); setFix(null); setDone("Correction sent to the Admin for approval."); })}>Send to Admin</Button>}>
        {fix && (
          <div className="space-y-3">
            <p className="text-sm text-slate-600">Recorded as <b>{MARK[fix.current]?.l}</b>. The register stays locked; the Admin approves the change.</p>
            <Field label="Correct status"><Select value={fix.new_status} onChange={(e) => setFix({ ...fix, new_status: e.target.value })} options={Object.entries(MARK).filter(([k]) => k !== fix.current).map(([k, m]) => ({ value: k, label: m.l }))} /></Field>
            <Field label="Reason"><Input value={fix.reason} onChange={(e) => setFix({ ...fix, reason: e.target.value })} placeholder="e.g. Arrived during the first period" /></Field>
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>
    </>
  );
}
