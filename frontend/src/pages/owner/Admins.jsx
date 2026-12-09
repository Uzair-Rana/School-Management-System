import { useState } from "react";
import { post, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Pager, Select, Table, dateTime, useAction, useApi } from "../../components/ui";

/** People list with add / disable / resend. Used by the Owner (Admins) and the Admin (Parents). */
export function PeopleList({ role, title, subtitle }) {
  const [page, setPage] = useState(1);
  const [data, reload] = useApi(`users?role=${role}&page=${page}`, [page]);
  const [campuses] = useApi(role === "ADMIN" ? "campuses" : null);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ full_name: "", email: "", phone: "", campus_id: "" });
  const { busy, error, run } = useAction();
  const act = (u, a) => run(async () => (await post(`users/${u.id}/${a}`), reload()));
  return (
    <>
      <PageHeader title={title} subtitle={subtitle} actions={<Button onClick={() => setOpen(true)}>Add {role.toLowerCase()}</Button>} />
      <Alert>{error}</Alert>
      <Card pad={false}>
        <Table rows={data && rows(data)} columns={[
          { key: "full_name", label: "Name" },
          { key: "email", label: "Email" },
          { key: "phone", label: "Phone" },
          { key: "status", label: "Status", render: (u) => <Chip value={u.status} /> },
          { key: "last_login", label: "Last login", render: (u) => dateTime(u.last_login) },
          { key: "x", label: "", render: (u) => (
            <div className="flex gap-1">
              {u.status === "INVITED" && <Button size="sm" variant="ghost" onClick={() => act(u, "resend-invite")}>Resend invite</Button>}
              {u.status === "DISABLED" ? <Button size="sm" variant="ghost" onClick={() => act(u, "restore")}>Restore</Button> : <Button size="sm" variant="ghost" onClick={() => confirm(`Remove ${u.email}? Their login stops at once.`) && act(u, "disable")}>Remove</Button>}
            </div>
          ) },
        ]} />
        <Pager data={data} page={page} onPage={setPage} />
      </Card>
      <Modal open={open} title={`Add ${role.toLowerCase()}`} onClose={() => setOpen(false)} footer={<Button disabled={busy} onClick={() => run(async () => { await post("users", { ...f, role, campus_id: f.campus_id || null }); setOpen(false); setF({ full_name: "", email: "", phone: "", campus_id: "" }); reload(); })}>Send invite</Button>}>
        <div className="space-y-3">
          <Field label="Name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
          <Field label="Email" hint="They get a link valid for 72 hours."><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Phone / WhatsApp"><Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
          {campuses && <Field label="Campus"><Select value={f.campus_id} onChange={(e) => setF({ ...f, campus_id: e.target.value })} placeholder="Choose" options={rows(campuses).map((c) => ({ value: c.id, label: c.name }))} /></Field>}
          <Alert>{error}</Alert>
        </div>
      </Modal>
    </>
  );
}

export default function Admins() {
  return <PeopleList role="ADMIN" title="Admins" subtitle="Admins run the school day to day: teachers, students, parents, fees." />;
}
