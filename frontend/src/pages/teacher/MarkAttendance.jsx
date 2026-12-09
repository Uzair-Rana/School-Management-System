import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { post, qs } from "../../api";
import { Alert, Button, Card, Field, Input, Modal, PageHeader, Select, cx, date, today, useAction, useApi } from "../../components/ui";
import { useAttendance, useLive } from "../../session";

const STATUSES = [
  ["PRESENT", "P", "bg-emerald-600"],
  ["ABSENT", "A", "bg-rose-600"],
  ["LATE", "L", "bg-amber-500"],
  ["LEAVE", "Lv", "bg-sky-600"],
  ["HALF_DAY", "½", "bg-yellow-500"],
];
const hhmm = (t) => (t ? String(t).slice(0, 5) : "");

/** A section's register. Follows the Owner's attendance method automatically:
 *  ONLINE    - teacher marks everyone.
 *  BIOMETRIC - read-only: device punches; teachers request corrections.
 *  HYBRID    - device punches pre-filled (🖐), teacher marks the rest and may change device rows. */
export default function MarkAttendance() {
  const { section } = useParams();
  const [sp] = useSearchParams();
  const period = sp.get("period") || "";
  const live = useLive("attendance", "settings", "timetable");
  const [touched, setTouched] = useState({});
  const navigate = useNavigate();
  const att = useAttendance();
  const [day, setDay] = useState(today());
  const [sheet, reload] = useApi(`attendance/sheet${qs({ section, date: day, period })}`, [day, att.method, period, live]);
  const [marks, setMarks] = useState({});
  const [fix, setFix] = useState(null);
  const [saved, setSaved] = useState("");
  const { busy, error, run } = useAction();
  const method = sheet?.method || att.method;

  useEffect(() => {
    // Live refresh (e.g. a device punch or another device) never overwrites taps you have not saved yet.
    if (sheet?.rows) setMarks((cur) => Object.fromEntries(sheet.rows.map((r) => [r.enrollment, touched[r.enrollment] ? cur[r.enrollment] : r.status || "PRESENT"])));
  }, [sheet]);

  const counts = Object.values(marks).reduce((a, s) => ({ ...a, [s]: (a[s] || 0) + 1 }), {});
  const fromDevice = sheet?.rows?.filter((r) => r.source === "BIOMETRIC").length || 0;
  const subtitle = !sheet ? "" : method === "BIOMETRIC"
    ? `Attendance comes from the biometric devices${sheet.closed ? "" : `. Students without a punch are marked absent at the cut-off time`}. ${sheet.can_correct ? "Request a correction if a device record is wrong." : ""}`
    : sheet.editable
      ? method === "HYBRID"
        ? `${fromDevice} marked by the device (🖐). Mark everyone else; everyone starts as present.`
        : "Everyone starts as present. Tap to change, then save."
      : `${date(day)} is closed.${sheet.can_correct ? " Request a correction for any change." : ""}`;

  return (
    <>
      <PageHeader
        title={`${sheet?.label || "Attendance"}${sheet?.period_name ? ` · ${sheet.period_name}` : ""}`}
        subtitle={subtitle}
        actions={<>
          <span className="rounded-full bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700">{method === "BIOMETRIC" ? "🖐 Biometric" : method === "HYBRID" ? "🔀 Device + teacher" : "📱 Online"}</span>
          <Input type="date" max={today()} value={day} onChange={(e) => setDay(e.target.value)} />
        </>}
      />
      {sheet && !sheet.working_day && <div className="mb-3"><Alert tone="warn">{date(day)} is not a working day in the school calendar.</Alert></div>}
      {sheet && !sheet.editable && sheet.not_editable_reason && method !== "BIOMETRIC" && <div className="mb-3"><Alert tone="info">{sheet.not_editable_reason}</Alert></div>}
      <Card pad={false}>
        <ul className="divide-y divide-slate-100">
          {sheet?.rows?.map((r) => (
            <li key={r.enrollment} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
              <span className="w-8 text-sm tabular-nums text-slate-500">{r.roll_number}</span>
              <span className="min-w-40 flex-1 text-sm font-medium">
                {r.student}
                {r.source === "BIOMETRIC" && <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-normal text-slate-600" title="Marked by the biometric device">🖐 {hhmm(r.check_in) || "device"}</span>}
                {r.parent_reply && <span className="block text-xs font-normal text-slate-500">Parent: {r.parent_reply}</span>}
              </span>
              {sheet.editable ? (
                <div className="flex gap-1">
                  {STATUSES.map(([s, label, color]) => (
                    <button key={s} title={s} onClick={() => (setMarks({ ...marks, [r.enrollment]: s }), setTouched({ ...touched, [r.enrollment]: true }))} className={cx("h-9 w-9 rounded-md text-xs font-semibold", marks[r.enrollment] === s ? `${color} text-white` : "bg-slate-100 text-slate-500")}>
                      {label}
                    </button>
                  ))}
                </div>
              ) : (
                <>
                  <span className="text-sm">{r.status?.replace("_", " ").toLowerCase() || (method === "BIOMETRIC" ? "no punch yet" : "not marked")}</span>
                  {r.log && sheet.can_correct && <Button size="sm" variant="ghost" onClick={() => setFix({ log: r.log, student: r.student, new_status: "PRESENT", reason: "" })}>Request correction</Button>}
                </>
              )}
            </li>
          ))}
        </ul>
      </Card>
      {sheet?.editable && (
        <div className="sticky bottom-0 mt-4 flex items-center justify-between rounded-lg border border-slate-200 bg-white p-3 shadow-lg">
          <span className="text-sm text-slate-600">{counts.PRESENT || 0} present · {counts.ABSENT || 0} absent · {counts.LATE || 0} late · {counts.LEAVE || 0} leave</span>
          <Button disabled={busy} onClick={() => run(async () => { await post("attendance/sheet", { section, date: day, period: period || null, entries: Object.entries(marks).map(([enrollment, status]) => ({ enrollment, status })) }); setTouched({}); setSaved("Saved. It is already showing on the Admin's and parents' screens."); reload(); })}>
            {busy ? "Saving…" : "Save attendance"}
          </Button>
        </div>
      )}
      <div className="mt-3 space-y-2"><Alert>{error}</Alert>{saved && <Alert tone="ok">{saved} <button className="underline" onClick={() => navigate("/teacher")}>Back to my classes</button></Alert>}</div>
      <Modal open={!!fix} title={`Correction: ${fix?.student}`} onClose={() => setFix(null)} footer={<Button onClick={() => run(async () => { await post("attendance/corrections", fix); setFix(null); setSaved("Correction sent to the Admin."); })}>Send to Admin</Button>}>
        {fix && (
          <div className="space-y-3">
            <Field label="Correct status"><Select value={fix.new_status} onChange={(e) => setFix({ ...fix, new_status: e.target.value })} options={STATUSES.map(([s]) => ({ value: s, label: s.replace("_", " ").toLowerCase() }))} /></Field>
            <Field label="Reason"><Input value={fix.reason} onChange={(e) => setFix({ ...fix, reason: e.target.value })} /></Field>
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>
    </>
  );
}
