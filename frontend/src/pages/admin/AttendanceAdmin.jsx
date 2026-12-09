import { useState } from "react";
import { post, qs, rows } from "../../api";
import { Alert, Button, Card, Chip, Input, PageHeader, Table, date, today, useAction, useApi } from "../../components/ui";
import { useAttendance, useLive, useSession } from "../../session";

export default function AttendanceAdmin() {
  const { user } = useSession();
  const att = useAttendance();
  const [day, setDay] = useState(today());
  const live = useLive("attendance", "settings");
  const [sum] = useApi(`attendance/summary${qs({ date: day })}`, [day, att.method, live]);
  const [section, setSection] = useState(null);
  const [sheet] = useApi(section ? `attendance/sheet${qs({ section, date: day })}` : null, [section, day, live]);
  const [corr, reloadCorr] = useApi("attendance/corrections?status=PENDING", [live]);
  const { error, run } = useAction();

  return (
    <>
      <PageHeader title="Attendance" subtitle={`Live view. Method set by the Owner: ${att.label}. You approve corrections.`}
        actions={<>
          <span className="rounded-full bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700">{att.method === "BIOMETRIC" ? "🖐 Biometric" : att.method === "HYBRID" ? "🔀 Device + teacher" : "📱 Online"}</span>
          <Input type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        </>} />
      <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
        <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" /> Live: updates as teachers mark, on any device
      </div>
      <Alert>{error}</Alert>
      {sum?.holiday && <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">🎉 {date(day)} is a holiday: <b>{sum.holiday}</b>. No registers are due.</div>}
      {sum?.totals?.registers_expected > 0 && (
        <div className={`mb-4 flex flex-wrap items-center gap-3 rounded-xl border p-3 ${sum.totals.registers_submitted === sum.totals.registers_expected ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50"}`}>
          <span className="text-2xl">📋</span>
          <div>
            <div className="font-semibold">{sum.totals.registers_submitted} of {sum.totals.registers_expected} class registers submitted · {date(day)}</div>
            <div className="text-xs text-slate-600">Teachers' submitted registers arrive here instantly. Classes still pending are listed below.</div>
          </div>
        </div>
      )}
      {corr && rows(corr).length > 0 && (
        <Card title="Corrections waiting for approval" className="mb-4" pad={false}>
          <Table rows={rows(corr)} columns={[
            { key: "date", label: "Date", render: (c) => date(c.date) },
            { key: "student", label: "Student" },
            { key: "section", label: "Section" },
            { key: "change", label: "Change", render: (c) => <span><Chip value={c.old_status} /> → <Chip value={c.new_status} /></span> },
            { key: "reason", label: "Reason" },
            { key: "requested_by_name", label: "Teacher" },
            { key: "x", label: "", render: (c) => user.role === "ADMIN" && (
              <div className="flex gap-1">
                <Button size="sm" onClick={() => run(async () => (await post(`attendance/corrections/${c.id}/approve`), reloadCorr()))}>Approve</Button>
                <Button size="sm" variant="ghost" onClick={() => run(async () => (await post(`attendance/corrections/${c.id}/reject`), reloadCorr()))}>Reject</Button>
              </div>
            ) },
          ]} />
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Sections · ${date(day)}`} pad={false}>
          <Table rows={sum?.sections} rowKey={(r) => r.section} onRow={(r) => setSection(r.section)} columns={[
            { key: "label", label: "Section" },
            { key: "register", label: "Register", render: (r) => r.submissions?.length
              ? <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800" title={r.submissions.map((x) => `${x.period ? `${x.period}: ` : ""}${x.by} at ${String(x.at).slice(11, 16)}`).join(" · ")}>
                  ✓ {r.submissions[0].by?.split(" ")[0]} · {new Date(r.submissions[0].at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}{r.submissions.length > 1 ? ` +${r.submissions.length - 1}` : ""}
                </span>
              : r.students ? <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500">Pending</span> : "—" },
            { key: "marked", label: "Marked", render: (r) => `${r.marked}/${r.students}` },
            { key: "PRESENT", label: "Present", render: (r) => r.PRESENT || 0 },
            { key: "ABSENT", label: "Absent", render: (r) => r.ABSENT || 0 },
            { key: "LATE", label: "Late", render: (r) => r.LATE || 0 },
            { key: "LEAVE", label: "Leave", render: (r) => r.LEAVE || 0 },
          ]} />
        </Card>
        <Card title={sheet?.label ? `Register: ${sheet.label}` : "Choose a section"} pad={false}
          actions={section && <a href={`/admin/register/${section}`} className="text-sm text-indigo-700 hover:underline">Open register</a>}>
          {sheet?.rows && <Table rows={sheet.rows} rowKey={(r) => r.enrollment} columns={[
            { key: "roll_number", label: "Roll" },
            { key: "student", label: "Student" },
            { key: "status", label: "Status", render: (r) => (r.status ? <Chip value={r.status} /> : <span className="text-slate-400">not marked</span>) },
            { key: "source", label: "Source", render: (r) => (r.source === "BIOMETRIC" ? `🖐 ${String(r.check_in || "").slice(0, 5)}` : r.source ? "📱 teacher" : "") },
            { key: "parent_reply", label: "Parent's reason" },
          ]} />}
        </Card>
      </div>
    </>
  );
}
