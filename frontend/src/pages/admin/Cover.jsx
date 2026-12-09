import { useState } from "react";
import { del, post, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Select, Tabs, cx, date, dateTime, today, useAction, useApi } from "../../components/ui";
import { useLive } from "../../session";

const hhmm = (t) => String(t || "").slice(0, 5);

/** Admin: absent teachers, cover for their lectures (free teachers only), and teachers' leave applications. */
export default function Cover() {
  const [tab, setTab] = useState("cover");
  const live = useLive("leave");
  const [pending] = useApi("leave?kind=STAFF_LEAVE&status=PENDING", [live]);
  const n = pending?.count || 0;
  return (
    <>
      <PageHeader title="Cover & leave" subtitle="When a teacher is absent, assign a free teacher to each of their lectures. The cover teacher is notified and takes that class's attendance." />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "cover", label: "Absent teachers & cover" }, { value: "leave", label: `Teachers' leave${n ? ` (${n})` : ""}` }]} />
      {tab === "cover" ? <CoverBoard /> : <StaffLeave />}
    </>
  );
}

function CoverBoard() {
  const live = useLive("timetable");
  const [day, setDay] = useState(today());
  const [board, reload] = useApi(`cover?date=${day}`, [day, live]);
  const [absentForm, setAbsentForm] = useState({ teacher: "", reason: "" });
  const [pick, setPick] = useState(null); // {lecture, absent teacher}
  const { busy, error, run } = useAction();
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Day"><Input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></Field>
        <div className="flex items-end gap-2 rounded-xl border border-slate-200 bg-white p-3">
          <Field label="Mark a teacher absent"><Select value={absentForm.teacher} onChange={(e) => setAbsentForm({ ...absentForm, teacher: e.target.value })} placeholder="Choose teacher" options={(board?.teachers || []).map((t) => ({ value: t.id, label: t.name }))} /></Field>
          <Field label="Reason"><Input value={absentForm.reason} onChange={(e) => setAbsentForm({ ...absentForm, reason: e.target.value })} placeholder="e.g. Sick" /></Field>
          <Button disabled={busy || !absentForm.teacher} onClick={() => run(async () => { await post("cover/absences", { ...absentForm, date: day }); setAbsentForm({ teacher: "", reason: "" }); reload(); })}>Mark absent</Button>
        </div>
      </div>
      <Alert>{error}</Alert>
      {board && (
        <div className={cx("mb-4 rounded-xl border p-3 text-sm", board.uncovered ? "border-amber-300 bg-amber-50 text-amber-900" : "border-emerald-200 bg-emerald-50 text-emerald-800")}>
          {board.absent.length === 0 ? `No teachers absent on ${date(day)}.` : board.uncovered ? `⚠ ${board.uncovered} lecture${board.uncovered > 1 ? "s" : ""} still need cover on ${date(day)}.` : `✓ Every lecture of absent teachers is covered on ${date(day)}.`}
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        {(board?.absent || []).map((a) => (
          <Card key={a.absence} title={<span>🚫 {a.teacher} <span className="ml-1 text-xs font-normal text-slate-500">{a.source === "LEAVE" ? "on approved leave" : "marked absent"}{a.reason ? ` · ${a.reason}` : ""}</span></span>}
            actions={<Button size="sm" variant="ghost" onClick={() => confirm(`Mark ${a.teacher} present again? Their cover assignments for this day are removed.`) && run(async () => (await del(`cover/absences/${a.absence}`), reload()))}>Undo</Button>}>
            {!a.lectures.length ? <p className="text-sm text-slate-500">No lectures on this day.</p> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {a.lectures.map((l) => (
                  <li key={l.entry} className="flex flex-wrap items-center gap-3 py-2">
                    <span className="w-24 text-xs text-slate-500">{l.period}<br />{hhmm(l.starts_at)}–{hhmm(l.ends_at)}</span>
                    <span className="flex-1"><b>{l.section}</b> · {l.subject}</span>
                    {l.cover ? (
                      <span className="flex items-center gap-1">
                        <Chip value="ACTIVE">Cover: {l.cover.teacher}</Chip>
                        <Button size="sm" variant="ghost" onClick={() => setPick({ ...l, absentTeacher: a.teacher })}>Change</Button>
                        <Button size="sm" variant="ghost" onClick={() => run(async () => (await del(`cover/substitutions/${l.cover.id}`), reload()))}>✕</Button>
                      </span>
                    ) : <Button size="sm" onClick={() => setPick({ ...l, absentTeacher: a.teacher })}>Assign cover</Button>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ))}
      </div>
      <PickCover pick={pick} day={day} onClose={() => setPick(null)} onDone={() => { setPick(null); reload(); }} />
    </>
  );
}

function PickCover({ pick, day, onClose, onDone }) {
  const [free] = useApi(pick ? `cover/free-teachers?entry=${pick.entry}&date=${day}` : null, [pick?.entry, day]);
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  if (!pick) return null;
  return (
    <Modal open title={`Cover · ${pick.section} · ${pick.subject} · ${pick.period}`} onClose={onClose}>
      <p className="mb-3 text-sm text-slate-600">For <b>{pick.absentTeacher}</b>, {date(day)} {hhmm(pick.starts_at)}–{hhmm(pick.ends_at)}. Only teachers who are free in this period are listed (fewest lectures first).</p>
      <Field label="Note for the cover teacher (optional)"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Continue chapter 4, exercise 4.2" /></Field>
      <div className="mt-3 max-h-72 space-y-1 overflow-y-auto">
        {free === null && <p className="text-sm text-slate-500">Finding free teachers…</p>}
        {free && !free.length && <Alert tone="warn">No teacher is free in this period.</Alert>}
        {(free || []).map((t) => (
          <button key={t.id} disabled={busy} onClick={() => run(async () => { await post("cover/substitutions", { entry: pick.entry, date: day, substitute: t.id, note }); onDone(); })}
            className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-left text-sm hover:border-indigo-400 hover:bg-indigo-50">
            <span className="font-medium">{t.name}</span>
            <span className="text-xs text-slate-500">{t.lectures_today} lecture{t.lectures_today === 1 ? "" : "s"} that day</span>
          </button>
        ))}
      </div>
      <div className="mt-2"><Alert>{error}</Alert></div>
    </Modal>
  );
}

function StaffLeave() {
  const live = useLive("leave");
  const [data, reload] = useApi("leave?kind=STAFF_LEAVE&page_size=200", [live]);
  const [decide, setDecide] = useState(null);
  const { busy, error, run } = useAction();
  const list = data ? rows(data) : [];
  return (
    <>
      <Alert>{error}</Alert>
      <div className="space-y-3">
        {!list.length && <Card>No leave applications from teachers.</Card>}
        {list.map((l) => (
          <Card key={l.id} title={<span>{l.applicant_name} · {l.leave_type_label} leave · {date(l.from_date)}{l.days > 1 ? ` – ${date(l.to_date)} (${l.days} days)` : ""}</span>}
            actions={<Chip value={l.status === "APPROVED" ? "ACTIVE" : l.status === "REJECTED" ? "FAILED" : l.status}>{l.status.toLowerCase()}</Chip>}>
            <p className="whitespace-pre-wrap text-sm">{l.message}</p>
            <div className="mt-2 text-xs text-slate-500">Sent {dateTime(l.created_at)}{l.decided_by_name ? ` · decided by ${l.decided_by_name}` : ""}{l.reply ? ` · "${l.reply}"` : ""}</div>
            {l.status === "PENDING" && (
              <div className="mt-3 flex gap-2">
                <Button size="sm" onClick={() => setDecide({ l, approve: true, reply: "" })}>Approve</Button>
                <Button size="sm" variant="secondary" onClick={() => setDecide({ l, approve: false, reply: "" })}>Reject</Button>
              </div>
            )}
          </Card>
        ))}
      </div>
      <Modal open={!!decide} title={decide?.approve ? "Approve leave" : "Reject leave"} onClose={() => setDecide(null)}
        footer={<Button disabled={busy} onClick={() => run(async () => { await post(`leave/${decide.l.id}/decide`, { approve: decide.approve, reply: decide.reply }); setDecide(null); reload(); })}>{decide?.approve ? "Approve" : "Reject"}</Button>}>
        {decide?.approve && <p className="mb-3 text-sm text-slate-600">{decide.l.applicant_name} will be marked absent on those school days, and their lectures will appear under “Absent teachers & cover” so you can assign cover.</p>}
        <Field label="Message to the teacher (optional)"><Input value={decide?.reply || ""} onChange={(e) => setDecide({ ...decide, reply: e.target.value })} /></Field>
      </Modal>
    </>
  );
}
