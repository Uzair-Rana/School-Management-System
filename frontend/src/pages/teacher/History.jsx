import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, PageHeader, Stat, cx, useApi } from "../../components/ui";
import { useLive } from "../../session";

const hhmm = (t) => String(t || "").slice(0, 5);
const iso = (d) => d.toLocaleDateString("en-CA");
const addDays = (s, n) => { const d = new Date(`${s}T00:00`); d.setDate(d.getDate() + n); return iso(d); };
const pretty = (s) => new Date(`${s}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

const BADGES = {
  SUBMITTED: ["bg-emerald-100 text-emerald-800", "✓ Register submitted"],
  OTHER: ["bg-slate-100 text-slate-600", null],
  RECORDED: ["bg-emerald-50 text-emerald-700", "✓ Attendance recorded"],
  ONCE_A_DAY: ["bg-slate-50 text-slate-400", "Register taken once a day"],
  NOT_YOURS: ["bg-slate-50 text-slate-400", "Not your register"],
  COVER: ["bg-amber-100 text-amber-800", "Cover lecture"],
  COVERED: ["bg-slate-100 text-slate-600", null],
};

function RegisterBadge({ l }) {
  if (!l.register) return <span className="rounded-full bg-rose-100 px-2 py-0.5 text-xs font-medium text-rose-700">✗ Not submitted</span>;
  const [cls, text] = BADGES[l.register] || BADGES.NOT_YOURS;
  return <span className={cx("rounded-full px-2 py-0.5 text-xs font-medium", cls)} title={l.submitted_at ? `Submitted ${hhmm(String(l.submitted_at).slice(11))}` : ""}>{text || (l.register === "COVERED" ? `Absent · covered by ${l.submitted_by}` : `Taken by ${l.submitted_by}`)}</span>;
}

/** A teacher's teaching record: each day's lectures (saved from that day's timetable) and whether the
 *  register was submitted. Browse week by week. */
export default function History() {
  const live = useLive("attendance", "timetable");
  const [week, setWeek] = useState(null);
  const [h] = useApi(`attendance/history${week ? `?week=${week}` : ""}`, [week, live]);
  if (!h?.days) return <PageHeader title="My teaching history" subtitle="Loading…" />;
  const ws = String(h.week_start);
  const isThisWeek = !week;
  const missed = h.summary.registers_missing ?? 0;
  return (
    <>
      <PageHeader title="My teaching history" subtitle="Your lectures day by day and whether each register was submitted. Kept as a record even if the timetable changes later."
        actions={<div className="flex items-center gap-1">
          <Button size="sm" variant="secondary" onClick={() => setWeek(addDays(ws, -7))}>← Previous week</Button>
          <span className="min-w-40 text-center text-sm font-medium">{pretty(ws)} – {pretty(String(h.week_end))}</span>
          <Button size="sm" variant="secondary" disabled={isThisWeek} onClick={() => setWeek(addDays(ws, 7))}>Next week →</Button>
          {!isThisWeek && <Button size="sm" variant="ghost" onClick={() => setWeek(null)}>This week</Button>}
        </div>} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Stat label="Lectures taught" value={h.summary.lectures} sub="so far this week" />
        <Stat label="Registers submitted" value={h.summary.registers_submitted} />
        <Stat label="Registers not submitted" value={missed} tone={missed ? "bad" : undefined} sub={missed ? "Ask the Admin if a register is missing" : "All done"} />
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        {h.days.map((d) => (
          <Card key={String(d.date)} title={<span>{d.weekday} · {pretty(String(d.date))}{String(d.date) === iso(new Date()) && <span className="ml-2 rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] text-white">Today</span>}</span>}
            className={cx(d.future && "opacity-60")}>
            {d.holiday ? <p className="text-sm font-medium text-rose-700">🎉 Holiday: {d.holiday}</p> : !d.lectures.length ? <p className="text-sm text-slate-400">No lectures.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {d.lectures.map((l, i) => (
                  <li key={i} className="flex items-center gap-3 py-2">
                    <span className="w-24 shrink-0 text-xs text-slate-500">{l.period}<br />{hhmm(l.starts_at)}–{hhmm(l.ends_at)}</span>
                    <span className="flex-1"><b>{l.subject}</b> · {l.section}{l.room ? ` · ${l.room}` : ""}</span>
                    {d.future ? <span className="text-xs text-slate-400">Upcoming</span> : <RegisterBadge l={l} />}
                    <Link to={`/teacher/attendance/${l.section_id}?date=${String(d.date)}`} className="text-xs text-indigo-700 hover:underline">Register</Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
