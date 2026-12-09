import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { del, get, patch, post, rows } from "../../api";
import { Alert, Button, Card, ChangedBy, Field, Input, Locked, Modal, PageHeader, Table, Tabs, cx, dateTime, useAction, useApi, useLiveApi } from "../../components/ui";
import { useFeature, useSession } from "../../session";
import AgencySettings from "./AgencySettings";

const TABS = [
  { value: "agency", label: "Agency" },
  { value: "attendance", label: "Attendance" },
  { value: "fees", label: "Fees & payments" },
  { value: "notifications", label: "Notifications" },
];

/** Agency-wide settings, shared by the Owner and the Admin: both pages edit the same stored values, so
 *  switching something off on one side is off on the other too. Open pages refresh every few seconds;
 *  teachers', parents' and students' screens pick changes up within a minute. The Agency tab (name, URL)
 *  is the Owner's only. */
export default function Settings() {
  const { user } = useSession();
  const isOwner = user?.role === "OWNER";
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || (isOwner ? "agency" : "attendance");
  const other = isOwner ? "your Admins" : "the Owner";
  return (
    <>
      <PageHeader title="Settings" subtitle={`Agency-wide settings, shared with ${other}: a change made here or there shows on both pages automatically, and every screen in the agency follows it.`} />
      <div className="mb-3 inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
        <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" /> Live · in sync with {other}
      </div>
      <Tabs tabs={TABS} value={tab} onChange={(t) => setSp({ tab: t })} />
      {tab === "agency" && (isOwner ? <AgencySettings embedded /> : <AgencyReadOnly />)}
      {tab === "attendance" && <AttendanceTab />}
      {tab === "fees" && <FeesTab />}
      {tab === "notifications" && <NotificationsTab />}
    </>
  );
}

// ---------------------------------------------------------------- attendance
const METHODS = [
  { value: "ONLINE", icon: "📱", title: "Online", text: "Teachers mark attendance in the app, one tap per class. Only their marks count." },
  { value: "BIOMETRIC", icon: "🖐", title: "Biometric", text: "Fingerprint / face devices at the gate mark students. No punch by the cut-off time = absent. Teachers can only request corrections." },
  { value: "HYBRID", icon: "🔀", title: "Both", text: "Device punches fill the register first; teachers mark everyone else and can correct device records in their classes." },
];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const hhmm = (t) => (t || "").slice(0, 5);

const TIMING_KEYS = ["school_starts_at", "school_ends_at", "late_after_minutes", "half_day_after", "absent_after", "working_days"];
const fromServer = (cfg) => ({ ...cfg, school_starts_at: hhmm(cfg.school_starts_at), school_ends_at: hhmm(cfg.school_ends_at), half_day_after: hhmm(cfg.half_day_after), absent_after: hhmm(cfg.absent_after) });
const sameTimings = (a, b) => TIMING_KEYS.every((k) => JSON.stringify(a?.[k]) === JSON.stringify(b?.[k]));

function AttendanceTab() {
  const { reloadSchool } = useSession();
  const [cfg, reload] = useLiveApi("attendance/settings");
  const [f, setF] = useState(null);
  const [base, setBase] = useState(null); // last server copy the form was filled from
  const [ok, setOk] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!cfg?.method) return;
    const server = fromServer(cfg);
    setF((cur) => {
      // Toggles and the method always follow the server; timings too unless you are mid-edit.
      if (!cur || sameTimings(cur, base)) return server;
      return { ...server, ...Object.fromEntries(TIMING_KEYS.map((k) => [k, cur[k]])) };
    });
    setBase(server);
  }, [cfg]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (cfg?.method) reloadSchool(); }, [cfg?.method, cfg?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!f) return <p className="text-sm text-slate-500">Loading…</p>;
  const editingTimings = !sameTimings(f, base);

  const save = (patchData, msg) =>
    run(async () => {
      await patch("attendance/settings", patchData);
      setOk(msg);
      reload();
      reloadSchool();
    });
  const usesDevices = f.method !== "ONLINE";

  return (
    <div className="space-y-4">
      <Card title="How is attendance taken?">
        <div className="grid gap-3 md:grid-cols-3">
          {METHODS.map((m) => {
            const lockedOut = m.value !== "ONLINE" && !cfg.biometric_allowed;
            const active = f.method === m.value;
            return (
              <button key={m.value} disabled={busy || lockedOut}
                onClick={() => !active && save({ method: m.value }, `Attendance method is now ${m.title}. Every screen has switched.`)}
                className={cx("relative rounded-xl border-2 p-4 text-left transition", active ? "border-indigo-600 bg-indigo-50 shadow-sm" : "border-slate-200 hover:border-indigo-300", lockedOut && "cursor-not-allowed opacity-60")}>
                {active && <span className="absolute right-3 top-3 rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold uppercase text-white">In use</span>}
                <div className="text-2xl">{m.icon}</div>
                <div className="mt-1 font-semibold">{m.title}</div>
                <p className="mt-1 text-xs text-slate-600">{m.text}</p>
                {lockedOut && <div className="mt-2 text-xs font-medium text-amber-700">🔒 Needs a plan with biometric devices</div>}
              </button>
            );
          })}
        </div>
        <p className="mt-3 text-xs text-slate-500">
          This decides what counts everywhere: teachers' registers, the Admin's attendance page, parents' and students' attendance,
          absence alerts and your dashboard.
        </p>
      </Card>

      <Card title="Who takes attendance">
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">How often</div>
            {[["DAILY", "Once a day", "One register per class per day."],
              ["EVERY_PERIOD", "Every period (lecture-wise)", "Each lecture's teacher marks their period, from the timetable. Period 1 sets the day's attendance."]].map(([v, t, h]) => (
              <label key={v} className={cx("mb-2 flex cursor-pointer items-start gap-2 rounded-lg border p-3 text-sm", f.frequency === v ? "border-indigo-500 bg-indigo-50" : "border-slate-200")}>
                <input type="radio" className="mt-1" checked={f.frequency === v} onChange={() => save({ frequency: v }, `Attendance is now taken ${t.toLowerCase()}.`)} />
                <span><span className="font-medium">{t}</span><span className="block text-xs text-slate-500">{h}</span></span>
              </label>
            ))}
          </div>
          <div className={cx(f.frequency === "EVERY_PERIOD" && "opacity-50")}>
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Who marks the daily register</div>
            {[["ASSIGNED", "Any teacher of the class", "Every teacher assigned to the class can mark it."],
              ["INCHARGE", "Class in-charge only", "Set each class's in-charge under Classes & subjects."],
              ["FIRST_PERIOD", "Teacher of the first lecture", "Taken from the timetable for that weekday, so Monday's and Friday's teacher can differ. Classes without a timetable that day fall back to their in-charge."]].map(([v, t, h]) => (
              <label key={v} className={cx("mb-2 flex cursor-pointer items-start gap-2 rounded-lg border p-3 text-sm", f.taken_by === v ? "border-indigo-500 bg-indigo-50" : "border-slate-200")}>
                <input type="radio" className="mt-1" disabled={f.frequency === "EVERY_PERIOD"} checked={f.taken_by === v} onChange={() => save({ taken_by: v }, `Attendance is now taken by: ${t.toLowerCase()}.`)} />
                <span><span className="font-medium">{t}</span><span className="block text-xs text-slate-500">{h}</span></span>
              </label>
            ))}
          </div>
        </div>
        {f.method === "BIOMETRIC" && <p className="mt-2 text-xs text-amber-700">With the biometric method the devices take attendance; these rules apply when you switch to Online or Both.</p>}
      </Card>

      <Card title="School timings and rules">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save({ school_starts_at: f.school_starts_at, school_ends_at: f.school_ends_at, late_after_minutes: Number(f.late_after_minutes), half_day_after: f.half_day_after, absent_after: f.absent_after, working_days: f.working_days }, "Timings saved."); }}>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <Field label="School starts"><Input type="time" value={f.school_starts_at} onChange={(e) => setF({ ...f, school_starts_at: e.target.value })} /></Field>
            <Field label="School ends"><Input type="time" value={f.school_ends_at} onChange={(e) => setF({ ...f, school_ends_at: e.target.value })} /></Field>
            <Field label="Late after (minutes)" hint="Grace period after start"><Input type="number" min="0" value={f.late_after_minutes} onChange={(e) => setF({ ...f, late_after_minutes: e.target.value })} /></Field>
            <Field label="Half day after" hint="Arriving later = half day"><Input type="time" value={f.half_day_after} onChange={(e) => setF({ ...f, half_day_after: e.target.value })} /></Field>
            <Field label="Absent if no punch by" hint={usesDevices ? "Biometric cut-off" : "Used with devices"}><Input type="time" value={f.absent_after} onChange={(e) => setF({ ...f, absent_after: e.target.value })} /></Field>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-slate-600">Working days</div>
            <div className="flex flex-wrap gap-1.5">
              {DAYS.map((d, i) => {
                const on = f.working_days.includes(i);
                return (
                  <button type="button" key={d} onClick={() => setF({ ...f, working_days: on ? f.working_days.filter((x) => x !== i) : [...f.working_days, i].sort() })}
                    className={cx("rounded-full border px-3 py-1 text-sm", on ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 text-slate-600")}>{d}</button>
                );
              })}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <Button disabled={busy || !editingTimings}>Save timings</Button>
            {editingTimings && <span className="text-xs text-amber-700">Unsaved changes</span>}
          </div>
        </form>
      </Card>

      <Card title="Alerts and corrections">
        <div className="space-y-3 text-sm">
          <Toggle checked={f.notify_absent} label="Alert parents when their child is absent or on leave" onChange={(v) => save({ notify_absent: v }, "Saved.")} />
          <Toggle checked={f.notify_late} label="Alert parents when their child arrives late" onChange={(v) => save({ notify_late: v }, "Saved.")} />
          <Toggle checked={f.teachers_can_correct} label={f.method === "HYBRID" ? "Teachers may change device records in their own classes" : "Teachers may request corrections after the day closes"} onChange={(v) => save({ teachers_can_correct: v }, "Saved.")} />
          <Toggle checked={f.auto_timetable} label="Automatic timetable: fill empty periods from each class's subject teachers (when subject teachers, periods or working days change)" onChange={(v) => save({ auto_timetable: v }, v ? "Automatic timetable on: empty periods are being filled." : "Automatic timetable off.")} />
        </div>
      </Card>

      {usesDevices && <Devices />}
      <Alert>{error}</Alert>
      {ok && <Alert tone="ok">{ok}</Alert>}
      <ChangedBy who={cfg.updated_by_name} at={cfg.updated_at} />
    </div>
  );
}

function Toggle({ checked, label, onChange }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-slate-100 px-3 py-2 hover:bg-slate-50">
      <span>{label}</span>
      <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
        className={cx("relative h-6 w-11 shrink-0 rounded-full transition", checked ? "bg-indigo-600" : "bg-slate-300")}>
        <span className={cx("absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition", checked ? "left-5" : "left-0.5")} />
      </button>
    </label>
  );
}

function Devices() {
  const [data, reload] = useLiveApi("attendance/devices", 10000);
  const [f, setF] = useState({ name: "", location: "" });
  const [token, setToken] = useState(null);
  const { busy, error, run } = useAction();
  const list = data?.devices || [];
  return (
    <Card title={`Biometric devices (${list.length}${data?.limit != null ? ` of ${data.limit}` : ""})`}>
      <form className="mb-3 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { const d = await post("attendance/devices", f); setToken(d); setF({ name: "", location: "" }); reload(); }); }}>
        <Input className="max-w-56" placeholder="Device name, e.g. Main gate" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <Input className="max-w-56" placeholder="Location" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
        <Button disabled={busy || !f.name}>Register device</Button>
      </form>
      <Alert>{error}</Alert>
      <Table rows={data ? list : null} empty="No devices yet." columns={[
        { key: "name", label: "Device" },
        { key: "location", label: "Location" },
        { key: "last_seen_at", label: "Last sync", render: (d) => (d.last_seen_at ? dateTime(d.last_seen_at) : "Never") },
        { key: "punches_received", label: "Punches", render: (d) => d.punches_received.toLocaleString() },
        { key: "x", label: "", render: (d) => <Button size="sm" variant="ghost" onClick={() => confirm(`Remove ${d.name}? Its punches will be refused.`) && run(async () => (await del(`attendance/devices/${d.id}`), reload()))}>Remove</Button> },
      ]} />
      <p className="mt-2 text-xs text-slate-500">Students are matched by their biometric ID, or their admission number when none is set.</p>
      <Modal open={!!token} title={`Device registered: ${token?.name}`} onClose={() => setToken(null)} footer={<Button onClick={() => setToken(null)}>Done</Button>}>
        <p className="text-sm">Enter this token in the attendance agent on the school computer. It is shown only once.</p>
        <code className="mt-2 block break-all rounded bg-slate-100 p-3 text-xs">{token?.token}</code>
        <p className="mt-2 text-xs text-slate-500">The agent sends punches to <code>/api/attendance/punches</code> with the headers <code>X-Device-Token</code> and <code>X-School</code>.</p>
      </Modal>
    </Card>
  );
}

// ---------------------------------------------------------------- fees
const FEE_KEYS = ["remind_days_before", "overdue_notice_day", "late_fee_day", "late_fee_amount", "call_list_day",
  "merchant_raast_iban", "merchant_jazzcash_id", "merchant_easypaisa_id"];
const sameFees = (a, b) => FEE_KEYS.every((k) => String(a?.[k] ?? "") === String(b?.[k] ?? ""));

function FeesTab() {
  const remindersOn = useFeature("fee_reminders");
  const [cfg, reload] = useLiveApi("fees/settings");
  const [f, setF] = useState(null);
  const [base, setBase] = useState(null);
  const [ok, setOk] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!cfg || Array.isArray(cfg)) return;
    setF((cur) => (!cur || sameFees(cur, base) ? cfg : cur)); // keep your unsaved edits
    setBase(cfg);
  }, [cfg]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!f) return <p className="text-sm text-slate-500">Loading…</p>;
  const editing = !sameFees(f, base);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="grid gap-4 lg:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => { const saved = await patch("fees/settings", Object.fromEntries(FEE_KEYS.map((k) => [k, f[k]]))); setF(saved); setBase(saved); setOk("Fee settings saved."); reload(); }); }}>
      <Card title="Reminder ladder and late fee">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Reminder: days before due"><Input type="number" value={f.remind_days_before} onChange={set("remind_days_before")} /></Field>
          <Field label="Overdue notice on day +"><Input type="number" value={f.overdue_notice_day} onChange={set("overdue_notice_day")} /></Field>
          <Field label="Late fee added on day +"><Input type="number" value={f.late_fee_day} onChange={set("late_fee_day")} /></Field>
          <Field label="Late fee amount (Rs)"><Input type="number" value={f.late_fee_amount} onChange={set("late_fee_amount")} /></Field>
          <Field label="Call list on day +"><Input type="number" value={f.call_list_day} onChange={set("call_list_day")} /></Field>
        </div>
        {!remindersOn && <div className="mt-3"><Locked feature="fee_reminders" inline>Automatic reminders need Silver or higher</Locked></div>}
      </Card>
      <Card title="Where parents pay (your merchant accounts)">
        <div className="space-y-3">
          <Field label="Raast ID / IBAN"><Input value={f.merchant_raast_iban} onChange={set("merchant_raast_iban")} /></Field>
          <Field label="JazzCash account"><Input value={f.merchant_jazzcash_id} onChange={set("merchant_jazzcash_id")} /></Field>
          <Field label="Easypaisa account"><Input value={f.merchant_easypaisa_id} onChange={set("merchant_easypaisa_id")} /></Field>
        </div>
        <p className="mt-2 text-xs text-slate-500">Parents see these on the Pay screen. Money goes straight to your account.</p>
      </Card>
      <div className="space-y-2 lg:col-span-2">
        <Alert>{error}</Alert>
        {ok && <Alert tone="ok">{ok}</Alert>}
        <div className="flex items-center gap-3">
          <Button disabled={busy || !editing}>Save fee settings</Button>
          {editing && <span className="text-xs text-amber-700">Unsaved changes</span>}
          <ChangedBy who={cfg?.updated_by_name} at={cfg?.updated_at} />
        </div>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------- notifications
const ALERT_LABELS = {
  absent_alert: "Absence / leave alert to parents",
  fee_receipt: "Fee receipt",
  fee_due: "Fee due reminder",
  fee_overdue: "Fee overdue notice",
  notice: "Notices and announcements",
  timetable_change: "Timetable changes (to students and teachers)",
  paper_submitted: "New exam paper sent (to Admins)",
  paper_status: "Exam paper status (to the teacher)",
  cover_needed: "Teacher absent, cover needed (to Admins)",
  cover_assigned: "Cover lecture assigned (to the cover teacher)",
  leave_request: "New leave application / message (to the teacher or Admins)",
  leave_decision: "Leave decision / reply (to the sender)",
  invite: "Account invites",
  daily_digest: "Daily summary",
};
const CHANNEL_ORDER = ["WHATSAPP", "SMS", "EMAIL"];
const CHANNEL_LABEL = { WHATSAPP: "WhatsApp", SMS: "SMS", EMAIL: "Email", PUSH: "App notification" };

function NotificationsTab() {
  const whatsappOn = useFeature("whatsapp_alerts");
  const [prefs, reloadPrefs] = useLiveApi("alert-preferences");
  const [usage] = useApi("messages/usage");
  const { error, run } = useAction();
  return (
    <div className="space-y-4">
      <Card title="Which messages are sent, and how (pick one or more channels each)">
        <div className="divide-y divide-slate-100">
          {prefs && rows(prefs).map((p) => <AlertRow key={p.id} p={p} onSaved={reloadPrefs} run={run} />)}
        </div>
        {usage && <p className="mt-2 text-xs text-slate-500">WhatsApp this month: {usage.whatsapp_this_month.toLocaleString()} of {usage.whatsapp_allowance ?? "unlimited"}. When the allowance runs out, alerts go by email.</p>}
        {!whatsappOn && <div className="mt-2"><Locked feature="whatsapp_alerts" inline>WhatsApp alerts need Silver or higher; until then they go by email</Locked></div>}
      </Card>
      <Privacy />
      <Alert>{error}</Alert>
    </div>
  );
}

const CHANNEL_CHIPS = [["WHATSAPP", "🟢 WhatsApp"], ["SMS", "✉️ SMS"], ["EMAIL", "📧 Email"], ["PUSH", "📱 App"]];

/** One message type: switch it on/off and pick one or more channels. */
function AlertRow({ p, onSaved, run }) {
  const chosen = p.channels || [p.channel];
  const toggle = (c) => {
    const next = chosen.includes(c) ? chosen.filter((x) => x !== c) : [...chosen, c];
    if (!next.length) return; // at least one channel; use the switch to turn the message off
    run(async () => (await patch(`alert-preferences/${p.id}`, { channels: next }), onSaved()));
  };
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
      <div>
        <div className="font-medium">{ALERT_LABELS[p.template] || p.template}</div>
        <div className="text-xs text-slate-500">{p.enabled ? `Sent by ${chosen.map((c) => CHANNEL_LABEL[c]).join(" + ")}` : "Not sent"}{p.updated_by_name ? ` · changed by ${p.updated_by_name}` : ""}</div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {CHANNEL_CHIPS.map(([c, label]) => {
          const on = chosen.includes(c);
          return (
            <button key={c} type="button" disabled={!p.enabled} onClick={() => toggle(c)} aria-pressed={on}
              title={on && chosen.length === 1 ? "At least one channel stays on; switch the message off instead" : ""}
              className={cx("rounded-full border px-2.5 py-1 text-xs font-medium transition disabled:opacity-40", on ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 text-slate-600 hover:border-indigo-400")}>
              {on ? "✓ " : ""}{label}
            </button>
          );
        })}
        <div className="ml-2 w-28"><Toggle checked={p.enabled} label={p.enabled ? "On" : "Off"} onChange={(v) => run(async () => (await patch(`alert-preferences/${p.id}`, { enabled: v }), onSaved()))} /></div>
      </div>
    </div>
  );
}

const MODES = [
  { value: "EVERYONE", label: "Everyone", hint: "All parents, teachers, students and admins" },
  { value: "GROUPS", label: "Only these groups", hint: "Pick groups below" },
  { value: "EXCEPT", label: "Everyone except…", hint: "Exclude specific people" },
  { value: "ONLY", label: "Only these people", hint: "Choose exactly who" },
];
const GROUPS = [["PARENTS", "Parents"], ["TEACHERS", "Teachers"], ["STUDENTS", "Students"], ["ADMINS", "Admins"]];

/** WhatsApp-status-style privacy for each channel. */
function Privacy() {
  const [pols, reload] = useLiveApi("channel-policies");
  return (
    <Card title="Message privacy (who may receive messages on each channel)">
      <p className="mb-3 text-sm text-slate-600">
        Like WhatsApp status privacy: choose who gets WhatsApp, SMS and email messages. People a channel excludes do not receive notices there;
        their important alerts (absence, fees) come by email instead. Turn on <b>auto-send</b> to send every notice on that channel automatically.
      </p>
      <div className="grid gap-4 lg:grid-cols-3">
        {[...(pols || [])].sort((a, b) => CHANNEL_ORDER.indexOf(a.channel) - CHANNEL_ORDER.indexOf(b.channel))
          .map((p) => <PolicyCard key={p.id} p={p} onSaved={reload} />)}
      </div>
    </Card>
  );
}

function PolicyCard({ p, onSaved }) {
  const [f, setF] = useState(p);
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const { busy, error, run } = useAction();
  const pick = (x) => JSON.stringify([x.enabled, x.mode, x.groups, x.people, x.auto_send_notices]);
  const [base, setBase] = useState(p);
  useEffect(() => {
    // Follow changes made on the other Settings page, unless you have unsaved edits on this card.
    setF((cur) => (pick(cur) === pick(base) ? p : cur));
    setBase(p);
  }, [p]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = pick(f) !== pick(p);
  const people = f.people_detail || [];
  const search = async (text) => {
    setQ(text);
    if (text.length < 2) return setFound([]);
    setFound(rows(await get(`users?q=${encodeURIComponent(text)}&page_size=8`)).filter((u) => !f.people.includes(u.id)));
  };
  const addPerson = (u) => { setF({ ...f, people: [...f.people, u.id], people_detail: [...people, { id: u.id, name: u.full_name || u.email, role: u.role }] }); setQ(""); setFound([]); };
  const removePerson = (id) => setF({ ...f, people: f.people.filter((x) => x !== id), people_detail: people.filter((x) => x.id !== id) });
  const icon = { WHATSAPP: "🟢", SMS: "✉️", EMAIL: "📧" }[p.channel];

  return (
    <div className={cx("rounded-xl border p-4", f.enabled ? "border-slate-200" : "border-dashed border-slate-300 bg-slate-50")}>
      <div className="mb-3 flex items-center justify-between">
        <div className="font-semibold">{icon} {CHANNEL_LABEL[p.channel]}</div>
        <Toggle checked={f.enabled} label="" onChange={(v) => setF({ ...f, enabled: v })} />
      </div>
      {f.enabled && (
        <>
          <div className="space-y-1">
            {MODES.map((m) => (
              <label key={m.value} className="flex cursor-pointer items-start gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-slate-50">
                <input type="radio" className="mt-1" checked={f.mode === m.value} onChange={() => setF({ ...f, mode: m.value })} />
                <span><span className="font-medium">{m.label}</span><span className="block text-xs text-slate-500">{m.hint}</span></span>
              </label>
            ))}
          </div>
          {f.mode === "GROUPS" && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {GROUPS.map(([g, l]) => {
                const on = f.groups.includes(g);
                return <button key={g} type="button" onClick={() => setF({ ...f, groups: on ? f.groups.filter((x) => x !== g) : [...f.groups, g] })} className={cx("rounded-full border px-3 py-1 text-xs", on ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 text-slate-600")}>{on ? "✓ " : ""}{l}</button>;
              })}
            </div>
          )}
          {(f.mode === "EXCEPT" || f.mode === "ONLY") && (
            <div className="mt-2">
              <div className="mb-1 flex flex-wrap gap-1">
                {people.map((u) => (
                  <span key={u.id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs">
                    {u.name} <span className="text-slate-400">· {u.role?.toLowerCase()}</span>
                    <button className="text-slate-400 hover:text-rose-600" onClick={() => removePerson(u.id)}>×</button>
                  </span>
                ))}
              </div>
              <div className="relative">
                <Input placeholder={f.mode === "EXCEPT" ? "Search people to exclude…" : "Search people to include…"} value={q} onChange={(e) => search(e.target.value)} />
                {found.length > 0 && (
                  <div className="absolute z-10 mt-1 w-full rounded-md border border-slate-200 bg-white shadow-lg">
                    {found.map((u) => <button key={u.id} type="button" onClick={() => addPerson(u)} className="block w-full px-3 py-1.5 text-left text-sm hover:bg-indigo-50">{u.full_name || u.email} <span className="text-xs text-slate-500">· {u.role.toLowerCase()} · {u.email}</span></button>)}
                  </div>
                )}
              </div>
            </div>
          )}
          <div className="mt-3 border-t border-slate-100 pt-3">
            <Toggle checked={f.auto_send_notices} label="Auto-send every notice" onChange={(v) => setF({ ...f, auto_send_notices: v })} />
          </div>
          <div className="mt-2 text-xs text-slate-500">
            Reaches now: {GROUPS.map(([g, l]) => `${p.reach?.[g] ?? 0} ${l.toLowerCase()}`).join(" · ")}
          </div>
          <div className="mt-1"><ChangedBy who={p.updated_by_name} at={p.updated_by_name ? p.updated_at : null} /></div>
        </>
      )}
      <Alert>{error}</Alert>
      {dirty && (
        <Button className="mt-3 w-full" disabled={busy} onClick={() => run(async () => { await patch(`channel-policies/${p.id}`, { enabled: f.enabled, mode: f.mode, groups: f.groups, people: f.people, auto_send_notices: f.auto_send_notices }); onSaved(); })}>
          Save {CHANNEL_LABEL[p.channel]} privacy
        </Button>
      )}
    </div>
  );
}


/** The Admin sees the agency's identity; only the Owner renames it or changes its URL. */
function AgencyReadOnly() {
  const [agency] = useApi("agency");
  if (!agency?.name) return <p className="text-sm text-slate-500">Loading…</p>;
  return (
    <Card title="Agency (managed by the Owner)">
      <dl className="grid gap-2 text-sm sm:grid-cols-2">
        <div><dt className="text-slate-500">Name</dt><dd className="font-medium">{agency.name}</dd></div>
        <div><dt className="text-slate-500">City</dt><dd className="font-medium">{agency.city || "—"}</dd></div>
        <div><dt className="text-slate-500">Address</dt><dd className="font-medium text-indigo-700">{agency.url}</dd></div>
        <div><dt className="text-slate-500">Owner</dt><dd className="font-medium">{agency.owner_name}</dd></div>
      </dl>
    </Card>
  );
}
