import { useState } from "react";
import { useParams } from "react-router-dom";
import { del, patch, post, rows } from "../../api";
import { Alert, Bar, Button, Card, Chip, Field, Input, Modal, PageHeader, Select, Table, Tabs, bytes, date, dateTime, money, useAction, useApi } from "../../components/ui";
import { useSession } from "../../session";



export default function SchoolDetail() {
  const { id } = useParams();
  const [s, reload] = useApi(`console/schools/${id}`);
  const [tab, setTab] = useState("overview");
  const [dialog, setDialog] = useState(null);
  const { busy, error, run } = useAction();
  if (!s || !s.subscription) return <PageHeader title="School" subtitle={error || "Loading…"} />;
  const sub = s.subscription;
  const act = (path, body) => run(async () => (await post(`console/schools/${id}/${path}`, body), setDialog(null), reload()));

  return (
    <>
      <PageHeader
        title={s.name}
        subtitle={<><a href={s.url} target="_blank" rel="noreferrer" className="text-indigo-700 hover:underline">{s.url}</a> · {s.owner_name} · {s.owner_email}</>}
        actions={
          <>
            <Chip value={sub.status} />
            <Button variant="secondary" onClick={() => setDialog("trial")}>Trial</Button>
            <Button variant="secondary" onClick={() => setDialog("payment")}>Record payment</Button>
            <Button variant="secondary" onClick={() => setDialog("plan")}>Change plan</Button>
            {sub.status === "SUSPENDED" || sub.status === "CANCELLED" ? (
              <Button onClick={() => act("reactivate", {})}>Reactivate</Button>
            ) : (
              <Button variant="danger" onClick={() => setDialog("suspend")}>Suspend</Button>
            )}
            <Button variant="secondary" onClick={() => setDialog("loginas")}>Log in as Owner</Button>
          </>
        }
      />
      <Alert>{error}</Alert>
      <Tabs value={tab} onChange={setTab} tabs={["overview", "members", "billing", "usage", "modules", "activity", "support"].map((t) => ({ value: t, label: t[0].toUpperCase() + t.slice(1) }))} />
      {tab === "overview" && <Overview s={s} reload={reload} />}
      {tab === "members" && <Members id={id} />}
      {tab === "billing" && <Billing s={s} id={id} reload={reload} />}
      {tab === "usage" && <Usage id={id} s={s} />}
      {tab === "modules" && <Modules s={s} id={id} reload={reload} />}
      {tab === "activity" && <Activity id={id} />}
      {tab === "support" && <Notes id={id} s={s} />}
      <Dialogs dialog={dialog} setDialog={setDialog} act={act} busy={busy} sub={sub} id={id} />
    </>
  );
}

function Overview({ s, reload }) {
  const [edit, setEdit] = useState(null);
  const { error, run } = useAction();
  const sub = s.subscription;
  const u = s.usage?.counts || {};
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Subscription">
        <dl className="space-y-1.5 text-sm">
          <Row k="Plan" v={`${sub.plan_name} · ${sub.period?.toLowerCase() || "—"}`} />
          <Row k="Status" v={<Chip value={sub.status} />} />
          <Row k="Trial ends" v={sub.pending_trial_days ? `${sub.pending_trial_days} days, starts when Owner accepts` : date(sub.trial_ends_on)} />
          <Row k="Paid until" v={date(sub.current_period_end)} />
          <Row k="Monthly value" v={money(s.monthly_value)} />
          <Row k="Total paid" v={money(s.total_paid)} />
        </dl>
      </Card>
      <Card title="Usage vs limits">
        <div className="space-y-3 text-sm">
          <Lim label="Students" used={u.students} limit={s.limits.max_students} />
          <Lim label="Admins" used={u.admins} limit={s.limits.max_admins} />
          <Lim label="Teachers" used={u.teachers} limit={s.limits.max_teachers} />
          <Lim label="WhatsApp this month" used={s.usage?.whatsapp_sent} limit={s.limits.whatsapp_month} />
          <div className="text-xs text-slate-500">Storage {bytes(s.usage?.storage_bytes)} / {s.limits.storage_gb ?? "∞"} GB · DB {bytes(s.usage?.db_bytes)}</div>
        </div>
      </Card>
      <Card title="Agency & Owner" actions={<Button size="sm" variant="ghost" onClick={() => setEdit({ name: s.name, slug: s.slug, city: s.city, owner_name: s.owner_name, owner_email: s.owner_email, owner_phone: s.owner_phone })}>Edit</Button>}>
        <dl className="space-y-1.5 text-sm">
          <Row k="Agency" v={s.name} />
          <Row k="URL name" v={`/a/${s.slug}`} />
          <Row k="Owner" v={s.owner_name} />
          <Row k="Email" v={s.owner_email} />
          <Row k="Phone" v={s.owner_phone || "—"} />
          <Row k="City" v={s.city || "—"} />
          <Row k="Joined" v={date(s.created_at)} />
          <Row k="Last activity" v={dateTime(s.last_activity_at)} />
        </dl>
      </Card>
      <Modal open={!!edit} title="Edit agency" onClose={() => setEdit(null)} footer={<Button onClick={() => run(async () => (await patch(`console/schools/${s.id}`, edit), setEdit(null), reload()))}>Save</Button>}>
        {edit && (
          <div className="space-y-3">
            {Object.keys(edit).map((k) => (
              <Field key={k} label={{ name: "Agency name", slug: "URL name (changes the agency's link)" }[k] || k.replace("_", " ")}><Input value={edit[k] || ""} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} /></Field>
            ))}
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>
    </div>
  );
}

const Row = ({ k, v }) => (
  <div className="flex justify-between gap-3">
    <dt className="text-slate-500">{k}</dt>
    <dd className="text-right font-medium">{v}</dd>
  </div>
);
const Lim = ({ label, used, limit }) => (
  <div className="flex items-center justify-between gap-3">
    <span>{label}</span>
    <Bar used={used} limit={limit} />
  </div>
);

function Members({ id }) {
  const [d, reload] = useApi(`console/schools/${id}/members`);
  const { error, run } = useAction();
  return (
    <Card title="Staff accounts" actions={<Button size="sm" variant="secondary" onClick={() => run(async () => (await post(`console/schools/${id}/resend-owner-invite`), alert("Invite sent")))}>Resend Owner invite</Button>}>
      <Alert>{error}</Alert>
      {d?.counts && <p className="mb-3 text-sm text-slate-500">Accounts by role: {Object.entries(d.counts).map(([r, n]) => `${n} ${r.toLowerCase()}`).join(" · ")}. Students and parents are counted, not listed, to keep student data private.</p>}
      <Table
        rows={d?.staff}
        rowKey={(r) => r.email}
        columns={[
          { key: "full_name", label: "Name" },
          { key: "email", label: "Email" },
          { key: "role", label: "Role", render: (r) => r.role.toLowerCase() },
          { key: "status", label: "Status", render: (r) => <Chip value={r.status} /> },
          { key: "last_login", label: "Last login", render: (r) => dateTime(r.last_login) },
          { key: "x", label: "", render: (r) => r.status !== "DISABLED" && <Button size="sm" variant="ghost" onClick={() => { const reason = prompt("Reason for disabling this login"); if (reason) run(async () => (await post(`console/schools/${id}/disable-member`, { email: r.email, reason }), reload())); }}>Disable</Button> },
        ]}
      />
    </Card>
  );
}

function Billing({ s }) {
  return (
    <Card title="Invoices" pad={false}>
      <Table
        rows={s.invoices}
        columns={[
          { key: "created_at", label: "Created", render: (r) => date(r.created_at) },
          { key: "period", label: "Period", render: (r) => `${date(r.period_start)} – ${date(r.period_end)}` },
          { key: "plan_code", label: "Plan" },
          { key: "amount", label: "Amount", render: (r) => money(r.amount, r.currency) },
          { key: "status", label: "Status", render: (r) => <Chip value={r.status} /> },
          { key: "method", label: "Method" },
          { key: "paid_at", label: "Paid", render: (r) => dateTime(r.paid_at) },
        ]}
      />
    </Card>
  );
}

function Usage({ id }) {
  const [hist, reload] = useApi(`console/schools/${id}/usage`);
  const { run } = useAction();
  const list = hist || [];
  const max = Math.max(1, ...list.map((h) => h.db_bytes));
  return (
    <Card title="Usage history (90 days)" actions={<Button size="sm" variant="secondary" onClick={() => run(async () => (await post(`console/schools/${id}/snapshot-now`), reload()))}>Take snapshot now</Button>}>
      {list.length === 0 && <p className="text-sm text-slate-500">No snapshots yet. They are taken every hour.</p>}
      <div className="flex h-32 items-end gap-1">
        {list.map((h) => (
          <div key={h.taken_at} className="flex-1 rounded-t bg-indigo-400" style={{ height: `${(h.db_bytes / max) * 110 + 4}px` }} title={`${date(h.taken_at)}: DB ${bytes(h.db_bytes)}, ${h.counts.students} students, ${h.active_users} active`} />
        ))}
      </div>
      <Table
        rows={[...list].reverse().slice(0, 14)}
        rowKey={(r) => r.taken_at}
        columns={[
          { key: "taken_at", label: "Day", render: (r) => date(r.taken_at) },
          { key: "students", label: "Students", render: (r) => r.counts.students },
          { key: "teachers", label: "Teachers", render: (r) => r.counts.teachers },
          { key: "parents", label: "Parents", render: (r) => r.counts.parents },
          { key: "active_users", label: "Daily active" },
          { key: "whatsapp_sent", label: "WhatsApp (month)" },
          { key: "db", label: "Database", render: (r) => bytes(r.db_bytes) },
          { key: "files", label: "Files", render: (r) => Object.entries(r.storage_bytes || {}).map(([k, v]) => `${k} ${bytes(v)}`).join(", ") || "—" },
        ]}
      />
    </Card>
  );
}

function Modules({ s, id, reload }) {
  const { error, run } = useAction();
  const [catalog] = useApi("console/feature-catalog");
  const MODULES = (catalog || []).filter((f) => f.kind === "feature");
  const [limits, setLimits] = useState({ max_students: "", max_admins: "", max_teachers: "", whatsapp_month: "", storage_gb: "" });
  const [deal, setDeal] = useState({ custom_price: "", discount_pct: "", ends_on: "" });
  const [addons] = useApi("console/addons");
  const [addon, setAddon] = useState("");
  const save = (extra_features, more = {}) => run(async () => (await post(`console/schools/${id}/overrides`, { extra_features, ...more }), reload()));
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Features (live)">
        <ul className="divide-y divide-slate-100 text-sm">
          {MODULES.map(({ key: m, label, status }) => (
            <li key={m} className="flex items-center justify-between py-2">
              <span>{label}{status === "soon" && <span className="ml-1 text-xs text-slate-400">(coming soon)</span>}</span>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={!!s.entitlements[m]} onChange={(e) => save({ [m]: e.target.checked })} />
                {s.entitlements[m] ? "On" : "Off"}
              </label>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-slate-500">Switching a feature here creates a per-school override on top of the plan.</p>
      </Card>
      <Card title="Per-school deal">
        <div className="grid grid-cols-2 gap-3">
          {Object.keys(limits).map((k) => (
            <Field key={k} label={`${k.replace(/_/g, " ")} (now ${s.entitlements[k] ?? "∞"})`}><Input type="number" value={limits[k]} onChange={(e) => setLimits({ ...limits, [k]: e.target.value })} /></Field>
          ))}
          <Field label="Custom price"><Input type="number" value={deal.custom_price} onChange={(e) => setDeal({ ...deal, custom_price: e.target.value })} /></Field>
          <Field label="Discount %"><Input type="number" value={deal.discount_pct} onChange={(e) => setDeal({ ...deal, discount_pct: e.target.value })} /></Field>
          <Field label="Ends on"><Input type="date" value={deal.ends_on} onChange={(e) => setDeal({ ...deal, ends_on: e.target.value })} /></Field>
        </div>
        <Button className="mt-3" onClick={() => save(Object.fromEntries(Object.entries(limits).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])), { custom_price: deal.custom_price || null, discount_pct: deal.discount_pct || 0, ends_on: deal.ends_on || null })}>
          Save deal
        </Button>
        <Alert>{error}</Alert>
        <ul className="mt-3 space-y-1 text-xs text-slate-600">
          {s.overrides.map((o) => (
            <li key={o.id} className="flex justify-between">
              <span>{JSON.stringify(o.extra_features)} {o.custom_price && `· price ${o.custom_price}`} {Number(o.discount_pct) > 0 && `· ${o.discount_pct}% off`} {o.ends_on && `· until ${o.ends_on}`}</span>
              <button className="text-rose-600" onClick={() => run(async () => (await del(`console/schools/${id}/overrides?id=${o.id}`), reload()))}>remove</button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Add-ons">
        <div className="flex gap-2">
          <Select value={addon} onChange={(e) => setAddon(e.target.value)} placeholder="Choose add-on" options={(addons ? rows(addons) : []).map((a) => ({ value: a.id, label: `${a.name} (${money(a.price)})` }))} />
          <Button disabled={!addon} onClick={() => run(async () => (await post(`console/schools/${id}/addons`, { addon, starts_on: new Date().toLocaleDateString("en-CA") }), reload()))}>Add</Button>
        </div>
        <ul className="mt-3 text-sm">
          {s.addons.map((a) => (<li key={a.id}>{a.addon_code} from {date(a.starts_on)}</li>))}
        </ul>
      </Card>
    </div>
  );
}

function Activity({ id }) {
  const [d] = useApi(`console/schools/${id}/activity`);
  return (
    <Card pad={false}>
      <Table rows={d} columns={[
        { key: "at", label: "When", render: (r) => dateTime(r.at) },
        { key: "actor", label: "Who", render: (r) => r.actor || "System" },
        { key: "action", label: "Action" },
        { key: "reason", label: "Reason / detail", render: (r) => r.reason || JSON.stringify(r.data) },
      ]} />
    </Card>
  );
}

function Notes({ id }) {
  const [d, reload] = useApi(`console/schools/${id}/notes`);
  const [text, setText] = useState("");
  const { run } = useAction();
  return (
    <Card title="Support notes">
      <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post(`console/schools/${id}/notes`, { text }), setText(""), reload())); }}>
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Add a note (onboarding, issue, call)…" />
        <Button>Add</Button>
      </form>
      <ul className="space-y-2 text-sm">
        {(d || []).map((n) => (
          <li key={n.id} className="rounded border border-slate-100 p-2"><div>{n.text}</div><div className="mt-1 text-xs text-slate-500">{n.author} · {dateTime(n.created_at)}</div></li>
        ))}
      </ul>
    </Card>
  );
}

function Dialogs({ dialog, setDialog, act, busy, sub }) {
  const [v, setV] = useState({ days: 7, reason: "", amount: "", method: "BANK", reference: "", period: sub.period || "MONTHLY", plan: "" });
  const [plans] = useApi("console/plans");
  const { signIn } = useSession();
  const close = () => setDialog(null);
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const id = window.location.pathname.split("/").pop();
  if (!dialog) return null;
  if (dialog === "trial")
    return (
      <Modal open title="Trial" onClose={close} footer={<>
        {sub.status === "TRIAL" && <Button variant="secondary" onClick={() => act("end-trial", {})}>End trial now</Button>}
        <Button disabled={busy} onClick={() => act(sub.status === "TRIAL" ? "extend-trial" : "grant-trial", { days: Number(v.days) })}>{sub.status === "TRIAL" ? "Extend" : "Grant"} trial</Button>
      </>}>
        <Field label="Days"><Input type="number" value={v.days} onChange={set("days")} /></Field>
      </Modal>
    );
  if (dialog === "payment")
    return (
      <Modal open title="Record manual payment" onClose={close} footer={<Button disabled={busy} onClick={() => act("record-payment", v)}>Record and activate</Button>}>
        <div className="space-y-3">
          <Field label="Period"><Select value={v.period} onChange={set("period")} options={[{ value: "MONTHLY", label: "Monthly" }, { value: "YEARLY", label: "Yearly" }]} /></Field>
          <Field label="Amount" hint="Leave empty to use the plan price (after any deal)."><Input type="number" value={v.amount} onChange={set("amount")} /></Field>
          <Field label="Method"><Select value={v.method} onChange={set("method")} options={["BANK", "RAAST", "JAZZCASH", "EASYPAISA", "CASH", "STRIPE"].map((m) => ({ value: m, label: m }))} /></Field>
          <Field label="Reference"><Input value={v.reference} onChange={set("reference")} /></Field>
        </div>
      </Modal>
    );
  if (dialog === "plan")
    return (
      <Modal open title="Change plan" onClose={close} footer={<Button disabled={busy || !v.plan} onClick={() => act("change-plan", { plan: v.plan, period: v.period })}>Change now</Button>}>
        <div className="space-y-3">
          <Field label="Plan"><Select value={v.plan} onChange={set("plan")} placeholder="Choose" options={(plans ? rows(plans) : []).map((p) => ({ value: p.id, label: `${p.name} (${money(p.monthly_price)}/mo)` }))} /></Field>
          <Field label="Period"><Select value={v.period} onChange={set("period")} options={[{ value: "MONTHLY", label: "Monthly" }, { value: "YEARLY", label: "Yearly" }]} /></Field>
        </div>
      </Modal>
    );
  if (dialog === "suspend")
    return (
      <Modal open title="Suspend school" onClose={close} footer={<><Button variant="secondary" onClick={() => act("cancel", { reason: v.reason })}>Cancel subscription</Button><Button variant="danger" disabled={!v.reason} onClick={() => act("suspend", { reason: v.reason })}>Suspend</Button></>}>
        <Field label="Reason (required, audited)"><Input value={v.reason} onChange={set("reason")} /></Field>
        <p className="mt-2 text-xs text-slate-500">Suspended: only the Owner can log in, to the renew page. Cancelled: no access, data kept for the retention period.</p>
      </Modal>
    );
  if (dialog === "loginas")
    return (
      <Modal open title="Log in as Owner" onClose={close} footer={<Button disabled={v.reason.length < 5} onClick={async () => {
        const d = await post(`console/schools/${id}/login-as`, { reason: v.reason });
        signIn({ ...d, user: { role: "OWNER", email: "support session" }, impersonating: true }, "school");
        window.location.href = "/owner";
      }}>Log in</Button>}>
        <Field label="Reason (required, written to the audit log)"><Input value={v.reason} onChange={set("reason")} /></Field>
        <p className="mt-2 text-xs text-slate-500">You will leave the console. Log out to return.</p>
      </Modal>
    );
  return null;
}
