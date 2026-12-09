import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, post, qs, rows } from "../../api";
import { Alert, Bar, Button, Card, Chip, Field, Input, Modal, PageHeader, Pager, Select, Table, bytes, date, money, useAction, useApi } from "../../components/ui";

const VIEWS = [
  { label: "All", params: {} },
  { label: "Trials ending this week", params: { trial_ending_days: 7 } },
  { label: "Near student limit", params: { near_limit: 1 } },
  { label: "Inactive 14+ days", params: { inactive_days: 14 } },
  { label: "Overdue", params: { status: "GRACE,READ_ONLY,SUSPENDED" } },
];

export default function Subscribers() {
  const [sp, setSp] = useSearchParams();
  const navigate = useNavigate();
  const [q, setQ] = useState(sp.get("q") || "");
  const params = Object.fromEntries(sp.entries());
  const [data, reload] = useApi(`console/schools${qs(params)}`, [sp.toString()]);
  const [plans] = useApi("console/plans");
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState([]);

  const list = data ? rows(data) : null;
  const exportCsv = async () => {
    const res = await api(`console/schools${qs({ ...params, export: "csv" })}`, { raw: true });
    const url = URL.createObjectURL(await res.blob());
    Object.assign(document.createElement("a"), { href: url, download: "subscribers.csv" }).click();
  };
  const bulk = async (body) => {
    await post("console/schools/bulk", { ids: selected, ...body });
    setSelected([]);
    reload();
  };

  return (
    <>
      <PageHeader
        title="Agencies"
        subtitle="Every agency on the platform, with the name its Owner chose and its own URL."
        actions={
          <>
            <Button variant="secondary" onClick={exportCsv}>
              Export
            </Button>
            <Button onClick={() => setOpen(true)}>Add agency</Button>
          </>
        }
      />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {VIEWS.map((v) => (
          <Button key={v.label} size="sm" variant="secondary" onClick={() => setSp(new URLSearchParams(Object.entries(v.params)))}>
            {v.label}
          </Button>
        ))}
        <form
          className="ml-auto flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setSp(new URLSearchParams({ ...params, q }));
          }}
        >
          <Input placeholder="Search agency, URL, owner, email, phone, city" value={q} onChange={(e) => setQ(e.target.value)} className="w-72" />
          <Select value={params.status || ""} onChange={(e) => setSp(new URLSearchParams({ ...params, status: e.target.value }))} placeholder="Any status" options={["TRIAL", "ACTIVE", "GRACE", "READ_ONLY", "SUSPENDED", "CANCELLED", "INVITED"].map((s) => ({ value: s, label: s }))} className="w-36" />
        </form>
      </div>
      {selected.length > 0 && (
        <div className="mb-3 flex items-center gap-2 rounded-md border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm">
          {selected.length} selected:
          <Button size="sm" variant="secondary" onClick={() => bulk({ action: "extend_trial", days: 7 })}>
            Extend trial 7 days
          </Button>
          <Button size="sm" variant="secondary" onClick={() => { const title = prompt("Announcement title"); if (title) bulk({ action: "announce", title, body: prompt("Message") || "" }); }}>
            Send announcement
          </Button>
        </div>
      )}
      <Card pad={false}>
        <Table
          rows={list}
          onRow={(r) => navigate(`/console/schools/${r.id}`)}
          columns={[
            {
              key: "sel",
              label: "",
              render: (r) => (
                <input type="checkbox" checked={selected.includes(r.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSelected((s) => (e.target.checked ? [...s, r.id] : s.filter((x) => x !== r.id)))} />
              ),
            },
            { key: "name", label: "Agency", render: (r) => (<div><div className="font-medium">{r.name}</div><a href={r.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="text-xs text-indigo-600 hover:underline">/a/{r.slug}</a></div>) },
            { key: "owner", label: "Owner", render: (r) => (<div><div>{r.owner_name}</div><div className="text-xs text-slate-500">{r.owner_email} · {r.city}</div></div>) },
            { key: "plan", label: "Plan", render: (r) => `${r.subscription?.plan_name} · ${(r.subscription?.period || "").toLowerCase()}` },
            { key: "status", label: "Status", render: (r) => <Chip value={r.subscription?.status} /> },
            { key: "renew", label: "Trial end / renewal", render: (r) => (r.days_left == null ? "—" : `${date(r.subscription.status === "TRIAL" ? r.subscription.trial_ends_on : r.subscription.current_period_end)} (${r.days_left}d)`) },
            { key: "students", label: "Students", render: (r) => <Bar used={r.usage?.counts?.students} limit={r.limits?.max_students} /> },
            { key: "staff", label: "Staff", render: (r) => (r.usage ? `${r.usage.counts.admins ?? 0} admins · ${r.usage.counts.teachers ?? 0} teachers` : "—") },
            { key: "storage", label: "Storage", render: (r) => `${bytes(r.usage?.storage_bytes)} / ${r.limits?.storage_gb ?? "∞"} GB` },
            { key: "wa", label: "WhatsApp", render: (r) => <Bar used={r.usage?.whatsapp_sent} limit={r.limits?.whatsapp_month} /> },
            { key: "last", label: "Last activity", render: (r) => date(r.last_activity_at) },
            { key: "rev", label: "Revenue", render: (r) => (<div className="text-xs"><div>{money(r.monthly_value)}/mo</div><div className="text-slate-500">{money(r.total_paid)} paid</div></div>) },
            { key: "joined", label: "Joined", render: (r) => date(r.created_at) },
          ]}
        />
        <Pager data={data} page={Number(params.page || 1)} onPage={(p) => setSp(new URLSearchParams({ ...params, page: p }))} />
      </Card>
      <AddOwner open={open} onClose={() => setOpen(false)} plans={plans ? rows(plans) : []} onDone={(s) => navigate(`/console/schools/${s.id}`)} />
    </>
  );
}

function AddOwner({ open, onClose, plans, onDone }) {
  const [f, setF] = useState({ name: "", subdomain: "", city: "", owner_name: "", owner_email: "", owner_phone: "", plan: "", period: "MONTHLY", trial_days: 30 });
  const [slugTouched, setSlugTouched] = useState(false);
  const auto = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 42);
  const { busy, error, run } = useAction();
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <Modal
      open={open}
      title="Add agency (Owner)"
      onClose={onClose}
      wide
      footer={
        <Button disabled={busy} onClick={() => run(async () => onDone(await post("console/schools", { ...f, plan: f.plan || plans[0]?.id, trial_days: f.trial_days === "" ? null : Number(f.trial_days) })))}>
          {busy ? "Creating agency…" : "Create agency and invite Owner"}
        </Button>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Agency name" hint="The Owner can rename it later."><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value, subdomain: slugTouched ? f.subdomain : auto(e.target.value) })} /></Field>
        <Field label="Agency URL name" hint={`${window.location.origin}/a/${f.subdomain || "agency-name"}`}><Input value={f.subdomain} onChange={(e) => { setSlugTouched(true); setF({ ...f, subdomain: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "") }); }} /></Field>
        <Field label="Owner name"><Input value={f.owner_name} onChange={set("owner_name")} /></Field>
        <Field label="Owner email"><Input type="email" value={f.owner_email} onChange={set("owner_email")} /></Field>
        <Field label="Owner phone / WhatsApp"><Input value={f.owner_phone} onChange={set("owner_phone")} /></Field>
        <Field label="City"><Input value={f.city} onChange={set("city")} /></Field>
        <Field label="Plan"><Select value={f.plan || plans[0]?.id || ""} onChange={set("plan")} options={plans.filter((p) => !p.is_retired).map((p) => ({ value: p.id, label: p.name }))} /></Field>
        <Field label="Billing period"><Select value={f.period} onChange={set("period")} options={[{ value: "MONTHLY", label: "Monthly" }, { value: "YEARLY", label: "Yearly" }]} /></Field>
        <Field label="Free trial (days)" hint="0 for no trial. The trial starts when the Owner accepts."><Input type="number" min="0" value={f.trial_days} onChange={set("trial_days")} /></Field>
      </div>
      <div className="mt-3"><Alert>{error}</Alert></div>
    </Modal>
  );
}
