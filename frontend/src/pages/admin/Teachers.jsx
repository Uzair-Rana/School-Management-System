import { useState } from "react";
import { post, put, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Pager, Select, Table, money, useAction, useApi } from "../../components/ui";
import { useSession } from "../../session";

export default function Teachers() {
  const { user } = useSession();
  const isAdmin = user.role === "ADMIN";
  const [page, setPage] = useState(1);
  const [data, reload] = useApi(`teachers?include_disabled=1&page=${page}`, [page]);
  const [sections] = useApi(isAdmin ? "sections" : null);
  const [subjects] = useApi(isAdmin ? "subjects" : null);
  const [campuses] = useApi("campuses");
  const [form, setForm] = useState(null);
  const [assign, setAssign] = useState(null);
  const { busy, error, run } = useAction();
  const secOpts = sections ? rows(sections).map((s) => ({ value: s.id, label: s.label })) : [];
  const subOpts = subjects ? rows(subjects).map((s) => ({ value: s.id, label: s.name })) : [];
  const blank = { full_name: "", email: "", phone: "", whatsapp_number: "", campus: "", base_salary: "", joined_on: "", assignments: [] };

  return (
    <>
      <PageHeader title="Teachers" actions={isAdmin && <Button onClick={() => setForm(blank)}>Add teacher</Button>} />
      <Alert>{error}</Alert>
      <Card pad={false}>
        <Table rows={data && rows(data)} columns={[
          { key: "full_name", label: "Name", render: (t) => <div><div className="font-medium">{t.full_name}</div><div className="text-xs text-slate-500">{t.email}</div></div> },
          { key: "phone", label: "Phone" },
          { key: "assignments", label: "Classes & subjects", render: (t) => t.assignments.map((a) => `${a.section_label} ${a.subject_name}`).join(", ") || "—" },
          { key: "base_salary", label: "Salary", render: (t) => money(t.base_salary) },
          { key: "status", label: "Status", render: (t) => <Chip value={t.status} /> },
          { key: "x", label: "", render: (t) => isAdmin && (
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setAssign({ id: t.id, name: t.full_name, list: t.assignments.map((a) => ({ section: a.section, subject: a.subject })) })}>Assign</Button>
              {t.status === "DISABLED" ? <Button size="sm" variant="ghost" onClick={() => run(async () => (await post(`teachers/${t.id}/restore`), reload()))}>Restore</Button> : <Button size="sm" variant="ghost" onClick={() => confirm(`Remove ${t.full_name}?`) && run(async () => (await post(`teachers/${t.id}/disable`), reload()))}>Remove</Button>}
            </div>
          ) },
        ]} />
        <Pager data={data} page={page} onPage={setPage} />
      </Card>

      <Modal open={!!form} wide title="Add teacher" onClose={() => setForm(null)} footer={<Button disabled={busy} onClick={() => run(async () => { await post("teachers", { ...form, campus: form.campus || rows(campuses)[0]?.id, base_salary: form.base_salary || 0, joined_on: form.joined_on || undefined }); setForm(null); reload(); })}>Add and send invite</Button>}>
        {form && (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Name"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
              <Field label="Email"><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
              <Field label="Phone"><Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
              <Field label="WhatsApp"><Input value={form.whatsapp_number} onChange={(e) => setForm({ ...form, whatsapp_number: e.target.value })} /></Field>
              <Field label="Base salary"><Input type="number" value={form.base_salary} onChange={(e) => setForm({ ...form, base_salary: e.target.value })} /></Field>
              <Field label="Joining date"><Input type="date" value={form.joined_on} onChange={(e) => setForm({ ...form, joined_on: e.target.value })} /></Field>
            </div>
            <Assignments list={form.assignments} onChange={(a) => setForm({ ...form, assignments: a })} secOpts={secOpts} subOpts={subOpts} />
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>

      <Modal open={!!assign} title={`Classes for ${assign?.name}`} onClose={() => setAssign(null)} footer={<Button onClick={() => run(async () => (await put(`teachers/${assign.id}/assignments`, { assignments: assign.list }), setAssign(null), reload()))}>Save</Button>}>
        {assign && <Assignments list={assign.list} onChange={(l) => setAssign({ ...assign, list: l })} secOpts={secOpts} subOpts={subOpts} />}
        <Alert>{error}</Alert>
      </Modal>
    </>
  );
}

function Assignments({ list, onChange, secOpts, subOpts }) {
  return (
    <div>
      <div className="mb-1 text-xs font-medium text-slate-600">Sections and subjects (current session). Teachers can only mark attendance for these.</div>
      {list.map((a, i) => (
        <div key={i} className="mb-2 flex gap-2">
          <Select value={a.section} onChange={(e) => onChange(list.map((x, j) => (j === i ? { ...x, section: Number(e.target.value) } : x)))} placeholder="Section" options={secOpts} />
          <Select value={a.subject} onChange={(e) => onChange(list.map((x, j) => (j === i ? { ...x, subject: Number(e.target.value) } : x)))} placeholder="Subject" options={subOpts} />
          <Button variant="ghost" onClick={() => onChange(list.filter((_, j) => j !== i))}>×</Button>
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => onChange([...list, { section: "", subject: "" }])}>+ Add class</Button>
    </div>
  );
}
