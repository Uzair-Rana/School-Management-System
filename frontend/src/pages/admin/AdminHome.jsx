import { Link } from "react-router-dom";
import { qs, rows } from "../../api";
import { Alert, Card, PageHeader, Stat, money, thisMonth, today, useApi } from "../../components/ui";
import { useLive } from "../../session";

export default function AdminHome() {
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
  return (
    <>
      <PageHeader title="Home" />
      {noSession && <div className="mb-4"><Alert tone="warn">Start here: <Link className="font-semibold underline" to="/admin/classes">create the current academic session, classes, sections and subjects</Link>, then add teachers and students (or import a CSV).</Alert></div>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Students marked today" value={`${t.marked || 0} / ${t.students || 0}`} sub={`${t.ABSENT || 0} absent · ${t.LATE || 0} late · ${t.LEAVE || 0} leave`} />
        <Stat label="Corrections waiting" value={pending} sub={<Link to="/admin/attendance" className="text-indigo-700">Review</Link>} tone={pending ? "bad" : undefined} />
        <Stat label="Fees collected this month" value={money(fees?.collected)} sub={`of ${money(fees?.billed)} billed`} />
        <Stat label="Receipts to verify" value={fees?.awaiting_verification ?? 0} sub={<Link to="/admin/fees" className="text-indigo-700">Open fees</Link>} />
      </div>
      {(cover?.absent?.length > 0 || leave?.count > 0) && (
        <Link to="/admin/cover" className={`mt-4 flex flex-wrap items-center gap-4 rounded-xl border p-4 ${cover?.uncovered ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-white"}`}>
          <span className="text-2xl">🧑‍🏫</span>
          <span className="flex-1">
            <b>{cover?.absent?.length || 0} teacher{cover?.absent?.length === 1 ? "" : "s"} absent today</b>
            {cover?.absent?.length ? ` (${cover.absent.map((a) => a.teacher).join(", ")})` : ""}
            {cover?.uncovered ? <span className="ml-2 font-semibold text-amber-800">· {cover.uncovered} lecture{cover.uncovered > 1 ? "s" : ""} need cover</span> : cover?.absent?.length ? <span className="ml-2 text-emerald-700">· all covered</span> : null}
            {leave?.count ? <span className="ml-2 text-indigo-700">· {leave.count} leave application{leave.count > 1 ? "s" : ""} waiting</span> : null}
          </span>
          <span className="text-sm font-medium text-indigo-700">Open Cover & leave →</span>
        </Link>
      )}
      <Card title="Sections not fully marked today" className="mt-4">
        <ul className="grid gap-1 text-sm sm:grid-cols-3">
          {(att?.sections || []).filter((s) => s.students && s.marked < s.students).map((s) => (
            <li key={s.section} className="flex justify-between rounded border border-slate-100 px-2 py-1"><span>{s.label}</span><span className="text-slate-500">{s.marked}/{s.students}</span></li>
          ))}
        </ul>
      </Card>
    </>
  );
}
