import { Link } from "react-router-dom";
import { qs, rows } from "../../api";
import Icon from "../../components/icons";
import { Alert, Card, Stat, cx, money, thisMonth, today, useApi } from "../../components/ui";
import { Hero, HeroChip, QuickAction, Ring, SectionTitle, firstName, greeting } from "../../components/visuals";
import { useLive, useSession } from "../../session";

const BREAKDOWN = [
  ["PRESENT", "Present", "bg-chalk-400"],
  ["LATE", "Late", "bg-pencil-400"],
  ["HALF_DAY", "Half day", "bg-pencil-200"],
  ["LEAVE", "Leave", "bg-indigo-400"],
  ["ABSENT", "Absent", "bg-brick-500"],
];

export default function AdminHome() {
  const { user, school } = useSession();
  const live = useLive("attendance", "fees", "timetable", "leave");
  const [cover] = useApi("cover", [live]);
  const [leave] = useApi("leave?kind=STAFF_LEAVE&status=PENDING", [live]);
  const [att] = useApi(`attendance/summary${qs({ date: today() })}`, [live]);
  const [fees] = useApi(`fees/vouchers/summary${qs({ month: thisMonth() })}`, [live]);
  const [corr] = useApi("attendance/corrections?status=PENDING", [live]);
  const [sessions] = useApi("sessions");
  const t = att?.totals || {};
  const pending = corr ? rows(corr).length : 0;
  const noSession = sessions && !rows(sessions).some((s) => s.is_current);
  const markedPct = t.students ? Math.round((100 * (t.marked || 0)) / t.students) : 0;
  const presentPct = t.marked ? Math.round((100 * ((t.marked || 0) - (t.ABSENT || 0))) / t.marked) : 0;
  const collectedPct = Number(fees?.billed) ? Math.round((100 * Number(fees?.collected || 0)) / Number(fees.billed)) : 0;
  const unmarked = (att?.sections || []).filter((s) => s.students && s.marked < s.students);
  const allSections = (att?.sections || []).filter((s) => s.students).sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
  const absentTeachers = cover?.absent?.length || 0;

  return (
    <>
      <Hero
        eyebrow={`${greeting()}, ${firstName(user)}!`}
        title={school?.name || "Your school"}
        subtitle="Here is how the school is doing today: attendance, cover, fees and what still needs you."
      >
        <HeroChip icon="check" value={`${markedPct}%`} label="registers marked" to="/admin/attendance" />
        <HeroChip icon="teacher" value={absentTeachers} label={`teacher${absentTeachers === 1 ? "" : "s"} away`} tone={cover?.uncovered ? "warn" : "chalk"} to="/admin/cover" />
        <HeroChip icon="coins" value={`${collectedPct}%`} label="fees collected" to="/admin/fees" />
        {pending > 0 && <HeroChip icon="alert" value={pending} label="corrections" tone="bad" to="/admin/attendance" />}
      </Hero>

      {noSession && (
        <div className="mb-5">
          <Alert tone="warn">
            Start here: <Link className="font-semibold underline" to="/admin/classes">create the current academic session, classes, sections and subjects</Link>, then add teachers and students (or import a CSV).
          </Alert>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon="student" accent="chalk" label="Students marked today" value={`${t.marked || 0} / ${t.students || 0}`} sub={`${t.ABSENT || 0} absent · ${t.LATE || 0} late · ${t.LEAVE || 0} leave`} />
        <Stat icon="check" accent="brick" label="Corrections waiting" value={pending} tone={pending ? "bad" : undefined} sub={<Link to="/admin/attendance" className="font-medium text-indigo-700 hover:underline">Review requests →</Link>} />
        <Stat icon="wallet" accent="indigo" label="Fees collected this month" value={money(fees?.collected)} sub={`of ${money(fees?.billed)} billed`} />
        <Stat icon="invoice" accent="pencil" label="Receipts to verify" value={fees?.awaiting_verification ?? 0} sub={<Link to="/admin/fees" className="font-medium text-indigo-700 hover:underline">Open fees →</Link>} />
      </div>

      {(absentTeachers > 0 || leave?.count > 0) && (
        <Link to="/admin/cover" className={cx("rise mt-5 flex flex-wrap items-center gap-4 rounded-xl border p-4 shadow-sm transition hover:shadow-md", cover?.uncovered ? "border-pencil-300 bg-pencil-50" : "border-slate-200 bg-white")}>
          <span className={cx("grid h-11 w-11 place-items-center rounded-xl", cover?.uncovered ? "bg-pencil-200 text-pencil-600" : "bg-indigo-50 text-indigo-700")}><Icon name="swap" /></span>
          <span className="flex-1 text-sm">
            <b className="font-display text-base">{absentTeachers} teacher{absentTeachers === 1 ? "" : "s"} absent today</b>
            {absentTeachers ? <span className="text-slate-600"> ({cover.absent.map((a) => a.teacher).join(", ")})</span> : ""}
            <span className="mt-0.5 block">
              {cover?.uncovered ? <span className="font-semibold text-pencil-600">{cover.uncovered} lecture{cover.uncovered > 1 ? "s" : ""} need cover</span> : absentTeachers ? <span className="text-chalk-500">All lectures covered</span> : null}
              {leave?.count ? <span className="ml-2 text-indigo-700">· {leave.count} leave application{leave.count > 1 ? "s" : ""} waiting</span> : null}
            </span>
          </span>
          <span className="text-sm font-semibold text-indigo-700">Open Cover & leave →</span>
        </Link>
      )}

      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card title="Today's attendance" className="rise">
          <div className="flex items-center gap-5">
            <Ring value={markedPct} color="#33684f">
              <div>
                <div className="font-display text-2xl font-semibold">{markedPct}%</div>
                <div className="text-[11px] text-slate-500">marked</div>
              </div>
            </Ring>
            <div className="flex-1 space-y-2">
              {BREAKDOWN.map(([k, label, color]) => {
                const n = t[k] || 0;
                const w = t.marked ? (100 * n) / t.marked : 0;
                return (
                  <div key={k}>
                    <div className="flex justify-between text-xs"><span className="text-slate-600">{label}</span><span className="font-semibold tabular-nums">{n}</span></div>
                    <div className="mt-1 h-1.5 rounded-full bg-slate-100"><div className={cx("h-1.5 rounded-full", color)} style={{ width: `${w}%` }} /></div>
                  </div>
                );
              })}
            </div>
          </div>
          <p className="mt-4 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <b className="text-slate-800">{presentPct}%</b> of marked students are in school today.
          </p>
        </Card>

        <Card title="Class registers" className="rise lg:col-span-2" actions={<span className="text-xs text-slate-500">{allSections.length - unmarked.length} of {allSections.length} complete</span>}>
          {allSections.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">No classes with students yet.</p>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {allSections.map((s) => {
                const pct = Math.round((100 * s.marked) / s.students);
                const done = s.marked >= s.students;
                return (
                  <li key={s.section}>
                    <Link to={`/admin/register/${s.section}`} className={cx("block rounded-lg border px-3 py-2 transition hover:shadow-sm", done ? "border-chalk-100 bg-chalk-50/60" : "border-slate-200 bg-white hover:border-indigo-200")}>
                      <div className="flex items-center justify-between text-sm">
                        <span className="font-semibold text-slate-800">{s.label}</span>
                        {done ? <span className="text-xs font-semibold text-chalk-500">✓ Done</span> : <span className="text-xs tabular-nums text-slate-500">{s.marked}/{s.students}</span>}
                      </div>
                      <div className="mt-1.5 h-1 rounded-full bg-slate-100"><div className={cx("h-1 rounded-full", done ? "bg-chalk-400" : "bg-pencil-400")} style={{ width: `${pct}%` }} /></div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      </div>

      <SectionTitle icon="sparkle">Quick actions</SectionTitle>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <QuickAction to="/admin/students" icon="student" title="Students" hint="Admissions, profiles, CSV import" tone="chalk" />
        <QuickAction to="/admin/timetable" icon="clock" title="Timetable" hint="Periods and teachers" tone="indigo" />
        <QuickAction to="/admin/fees" icon="coins" title="Fees" hint="Vouchers, receipts, dues" tone="pencil" />
        <QuickAction to="/admin/notices" icon="bell" title="Notices" hint="Tell parents and staff" tone="brick" />
      </div>
    </>
  );
}
