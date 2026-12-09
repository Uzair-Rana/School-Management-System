import { useEffect, useState } from "react";
import { del, post, put, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, PageHeader, Select, Table, dateTime, useAction, useApi } from "../../components/ui";

const KEYS = [
  ["trial_days", "Default trial length (days)", "number"],
  ["grace_days", "Grace period (days overdue)", "number"],
  ["read_only_until_day", "Read-only until day", "number"],
  ["retention_days", "Keep data after cancel (days)", "number"],
  ["invite_expiry_hours", "Invite link valid (hours)", "number"],
  ["banner", "Banner shown in every school", "text"],
  ["payment_instructions", "Payment instructions for Owners", "text"],
];

export default function ConsoleSettings() {
  const [data, reload] = useApi("console/settings");
  const [f, setF] = useState(null);
  const [ok, setOk] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => { if (data && !Array.isArray(data)) setF(data); }, [data]);

  return (
    <>
      <PageHeader title="Settings & team" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Platform settings">
          {f && (
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await put("console/settings", Object.fromEntries(KEYS.map(([k, , t]) => [k, t === "number" ? Number(f[k]) : f[k] || ""]).concat([["maintenance_mode", !!f.maintenance_mode]]))); setOk("Saved."); reload(); }); }}>
              {KEYS.map(([k, label, t]) => (
                <Field key={k} label={label}><Input type={t} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>
              ))}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.maintenance_mode} onChange={(e) => setF({ ...f, maintenance_mode: e.target.checked })} /> Maintenance mode</label>
              <Alert>{error}</Alert>
              {ok && <Alert tone="ok">{ok}</Alert>}
              <Button disabled={busy}>Save settings</Button>
            </form>
          )}
        </Card>
        <Team />
      </div>
    </>
  );
}

function Team() {
  const [data, reload] = useApi("console/team");
  const [f, setF] = useState({ email: "", full_name: "", platform_role: "SUPPORT", password: "" });
  const { error, run } = useAction();
  return (
    <Card title="Your team">
      <form className="mb-3 grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("console/team", f); setF({ email: "", full_name: "", platform_role: "SUPPORT", password: "" }); reload(); }); }}>
        <Input placeholder="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <Input placeholder="Full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
        <Select value={f.platform_role} onChange={(e) => setF({ ...f, platform_role: e.target.value })} options={["SUPER_ADMIN", "SALES", "SUPPORT", "FINANCE"].map((r) => ({ value: r, label: r.replace("_", " ") }))} />
        <Input type="password" placeholder="Temporary password (10+)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <Button className="sm:col-span-2">Add team member</Button>
      </form>
      <Alert>{error}</Alert>
      <Table rows={data && rows(data)} columns={[
        { key: "email", label: "Email" },
        { key: "platform_role", label: "Role" },
        { key: "is_active", label: "Status", render: (u) => <Chip value={u.is_active ? "ACTIVE" : "DISABLED"} /> },
        { key: "last_login", label: "Last login", render: (u) => dateTime(u.last_login) },
        { key: "x", label: "", render: (u) => u.is_active && <Button size="sm" variant="ghost" onClick={() => run(async () => (await del(`console/team/${u.id}`), reload()))}>Disable</Button> },
      ]} />
    </Card>
  );
}
