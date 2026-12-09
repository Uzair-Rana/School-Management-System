import { useEffect, useState } from "react";
import { post, rows } from "../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Select, Tabs, Textarea, date, dateTime, today, useAction, useApi } from "../components/ui";
import { useLive, useSession } from "../session";

const LEAVE_TYPES = [["SICK", "Sick"], ["CASUAL", "Casual"], ["FAMILY", "Family / urgent"], ["OTHER", "Other"]];
const chip = (s) => <Chip value={s === "APPROVED" || s === "ANSWERED" ? "ACTIVE" : s === "REJECTED" ? "FAILED" : s === "CANCELLED" ? "DISABLED" : "PENDING"}>{s.toLowerCase()}</Chip>;

function RequestCard({ l, children }) {
  return (
    <Card title={<span>{l.kind === "STUDENT_MESSAGE" ? "💬" : "📝"} {l.kind_label}{l.student_name ? ` · ${l.student_name}` : ""}{l.section ? ` (${l.section})` : ""}</span>} actions={chip(l.status)}>
      {l.from_date && <div className="mb-1 text-sm font-medium">{l.leave_type_label} · {date(l.from_date)}{l.days > 1 ? ` – ${date(l.to_date)} (${l.days} days)` : ""}</div>}
      {l.subject && <div className="text-sm font-semibold">{l.subject}</div>}
      <p className="whitespace-pre-wrap text-sm text-slate-700">{l.message}</p>
      <div className="mt-2 text-xs text-slate-500">From {l.applicant_name}{l.recipient_name ? ` to ${l.recipient_name}` : ""} · {dateTime(l.created_at)}</div>
      {l.reply && <div className="mt-2 rounded-lg bg-indigo-50 p-2 text-sm"><b>{l.decided_by_name}:</b> {l.reply}</div>}
      {children}
    </Card>
  );
}

/** Teachers: inbox from students / parents + their own leave to the Admin.
 *  Students / parents: leave applications and messages to their class teachers. */
export default function LeaveMessages() {
  const { user } = useSession();
  return user?.role === "TEACHER" ? <TeacherLeave /> : <FamilyLeave />;
}

// ---------------------------------------------------------------- teacher
function TeacherLeave() {
  const live = useLive("leave");
  const [tab, setTab] = useState("inbox");
  const [inbox, reloadIn] = useApi("leave?box=inbox&page_size=200", [live]);
  const [sent, reloadSent] = useApi("leave?box=sent&page_size=200", [live]);
  const [decide, setDecide] = useState(null);
  const [apply, setApply] = useState(false);
  const { busy, error, run } = useAction();
  const pending = inbox ? rows(inbox).filter((l) => l.status === "PENDING").length : 0;
  return (
    <>
      <PageHeader title="Leave & messages" subtitle="Requests and messages from your students and their parents, and your own leave applications to the Admin."
        actions={<Button onClick={() => setApply(true)}>Apply for leave</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "inbox", label: `From students${pending ? ` (${pending})` : ""}` }, { value: "mine", label: "My leave" }]} />
      <Alert>{error}</Alert>
      <div className="space-y-3">
        {tab === "inbox" && inbox && !rows(inbox).length && <Card>No requests yet.</Card>}
        {tab === "inbox" && (inbox ? rows(inbox) : []).map((l) => (
          <RequestCard key={l.id} l={l}>
            {l.status === "PENDING" && (
              <div className="mt-3 flex gap-2">
                {l.kind === "STUDENT_LEAVE" ? <>
                  <Button size="sm" onClick={() => setDecide({ l, approve: true, reply: "" })}>Approve leave</Button>
                  <Button size="sm" variant="secondary" onClick={() => setDecide({ l, approve: false, reply: "" })}>Reject</Button>
                </> : <Button size="sm" onClick={() => setDecide({ l, approve: null, reply: "" })}>Reply</Button>}
              </div>
            )}
          </RequestCard>
        ))}
        {tab === "mine" && sent && !rows(sent).length && <Card>You have not applied for leave.</Card>}
        {tab === "mine" && (sent ? rows(sent) : []).map((l) => (
          <RequestCard key={l.id} l={l}>
            {l.status === "PENDING" && <Button size="sm" variant="ghost" className="mt-2" onClick={() => run(async () => (await post(`leave/${l.id}/cancel`), reloadSent()))}>Cancel request</Button>}
          </RequestCard>
        ))}
      </div>

      <Modal open={!!decide} title={decide?.l.kind === "STUDENT_MESSAGE" ? "Reply" : decide?.approve ? "Approve leave" : "Reject leave"} onClose={() => setDecide(null)}
        footer={<Button disabled={busy || (decide?.approve === null && !decide?.reply)} onClick={() => run(async () => { await post(`leave/${decide.l.id}/decide`, decide.approve === null ? { reply: decide.reply } : { approve: decide.approve, reply: decide.reply }); setDecide(null); reloadIn(); })}>Send</Button>}>
        {decide?.approve && <p className="mb-3 text-sm text-slate-600">Those school days will be marked <b>Leave</b> in the register automatically (no absence alert to the parent).</p>}
        <Field label={decide?.approve === null ? "Your reply" : "Message (optional)"}><Textarea rows={3} value={decide?.reply || ""} onChange={(e) => setDecide({ ...decide, reply: e.target.value })} /></Field>
      </Modal>
      <ApplyStaffLeave open={apply} onClose={() => setApply(false)} onDone={() => { setApply(false); setTab("mine"); reloadSent(); }} />
    </>
  );
}

function ApplyStaffLeave({ open, onClose, onDone }) {
  const [f, setF] = useState({ leave_type: "SICK", from_date: today(), to_date: today(), message: "" });
  const { busy, error, run } = useAction();
  return (
    <Modal open={open} title="Apply for leave (to the Admin)" onClose={onClose}
      footer={<Button disabled={busy || !f.message} onClick={() => run(async () => { await post("leave", { ...f, kind: "STAFF_LEAVE" }); onDone(); })}>Send to Admin</Button>}>
      <div className="space-y-3">
        <Field label="Type"><Select value={f.leave_type} onChange={(e) => setF({ ...f, leave_type: e.target.value })} options={LEAVE_TYPES.map(([v, l]) => ({ value: v, label: l }))} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="From"><Input type="date" value={f.from_date} onChange={(e) => setF({ ...f, from_date: e.target.value, to_date: e.target.value > f.to_date ? e.target.value : f.to_date })} /></Field>
          <Field label="To"><Input type="date" min={f.from_date} value={f.to_date} onChange={(e) => setF({ ...f, to_date: e.target.value })} /></Field>
        </div>
        <Field label="Reason"><Textarea rows={3} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></Field>
        <p className="text-xs text-slate-500">If approved, the Admin arranges cover for your lectures on those days.</p>
        <Alert>{error}</Alert>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- student / parent
function FamilyLeave() {
  const { user } = useSession();
  const live = useLive("leave");
  const [me] = useApi("me");
  const [students] = useApi(user?.role === "STUDENT" ? "students" : null);
  const children = user?.role === "PARENT" ? me?.children || [] : (students ? rows(students) : []).map((s) => ({ id: s.id, full_name: s.full_name }));
  const [list, reload] = useApi("leave?page_size=200", [live]);
  const [compose, setCompose] = useState(null); // "STUDENT_LEAVE" | "STUDENT_MESSAGE"
  const { run } = useAction();
  return (
    <>
      <PageHeader title="Leave & messages" subtitle="Send a leave application or a message to the class teacher. You will be notified when they answer."
        actions={<>
          <Button onClick={() => setCompose("STUDENT_LEAVE")}>📝 Leave application</Button>
          <Button variant="secondary" onClick={() => setCompose("STUDENT_MESSAGE")}>💬 Message a teacher</Button>
        </>} />
      <div className="space-y-3">
        {list && !rows(list).length && <Card>Nothing sent yet.</Card>}
        {(list ? rows(list) : []).map((l) => (
          <RequestCard key={l.id} l={l}>
            {l.status === "PENDING" && <Button size="sm" variant="ghost" className="mt-2" onClick={() => run(async () => (await post(`leave/${l.id}/cancel`), reload()))}>Cancel</Button>}
          </RequestCard>
        ))}
      </div>
      <Compose kind={compose} children_={children} onClose={() => setCompose(null)} onDone={() => { setCompose(null); reload(); }} />
    </>
  );
}

function Compose({ kind, children_, onClose, onDone }) {
  const [f, setF] = useState({ student: "", recipient: "", leave_type: "SICK", from_date: today(), to_date: today(), subject: "", message: "" });
  const sid = f.student || children_[0]?.id || "";
  const [teachers] = useApi(kind && sid ? `leave/teachers?student=${sid}` : null, [kind, sid]);
  const { busy, error, run } = useAction();
  useEffect(() => { if (teachers?.length && !f.recipient) setF((x) => ({ ...x, recipient: teachers[0].id })); }, [teachers]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!kind) return null;
  const isLeave = kind === "STUDENT_LEAVE";
  return (
    <Modal open title={isLeave ? "Leave application" : "Message to a teacher"} onClose={onClose}
      footer={<Button disabled={busy || !f.message || !sid} onClick={() => run(async () => { await post("leave", { ...f, kind, student: sid, ...(isLeave ? {} : { from_date: null, to_date: null }) }); onDone(); })}>Send</Button>}>
      <div className="space-y-3">
        {children_.length > 1 && <Field label="For"><Select value={sid} onChange={(e) => setF({ ...f, student: e.target.value, recipient: "" })} options={children_.map((c) => ({ value: c.id, label: c.full_name }))} /></Field>}
        <Field label="To"><Select value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })} options={(teachers || []).map((t) => ({ value: t.id, label: `${t.name}${t.incharge ? " (class in-charge)" : ""}` }))} /></Field>
        {isLeave && <>
          <Field label="Type"><Select value={f.leave_type} onChange={(e) => setF({ ...f, leave_type: e.target.value })} options={LEAVE_TYPES.map(([v, l]) => ({ value: v, label: l }))} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="From"><Input type="date" value={f.from_date} onChange={(e) => setF({ ...f, from_date: e.target.value, to_date: e.target.value > f.to_date ? e.target.value : f.to_date })} /></Field>
            <Field label="To"><Input type="date" min={f.from_date} value={f.to_date} onChange={(e) => setF({ ...f, to_date: e.target.value })} /></Field>
          </div>
        </>}
        <Field label="Subject (optional)"><Input value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></Field>
        <Field label={isLeave ? "Reason" : "Message"}><Textarea rows={4} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></Field>
        {teachers && !teachers.length && <Alert tone="warn">Your class has no teacher assigned yet.</Alert>}
        <Alert>{error}</Alert>
      </div>
    </Modal>
  );
}
