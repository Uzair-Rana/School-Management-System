import { useState } from "react";
import { api, post, qs, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Pager, Select, Table, date, useAction, useApi } from "../../components/ui";
import { api as apiRaw } from "../../api";
import { useFeature, useSession } from "../../session";
import { Locked } from "../../components/ui";

export default function Students() {
  const { user } = useSession();
  const isAdmin = user.role === "ADMIN";
  const canImport = useFeature("csv_import");
  const canExport = useFeature("data_export");
  const [filters, setFilters] = useState({ q: "", section: "", status: "", fee_status: "", attendance_band: "" });
  const [page, setPage] = useState(1);
  const [data, reload] = useApi(`students${qs({ ...filters, page })}`, [JSON.stringify(filters), page]);
  const [sections] = useApi("sections");
  const [sessions] = useApi("sessions");
  const [add, setAdd] = useState(false);
  const [detail, setDetail] = useState(null);
  const [promote, setPromote] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const secOpts = sections ? rows(sections).map((s) => ({ value: s.id, label: s.label })) : [];
  const set = (k) => (e) => {
    setFilters({ ...filters, [k]: e.target.value });
    setPage(1);
  };

  return (
    <>
      <PageHeader title="Students" subtitle={data?.count != null ? `${data.count} students` : ""} actions={<>
        {canExport ? <Button variant="secondary" onClick={() => downloadCsv(`students${qs({ ...filters, export: "csv" })}`, "students.csv")}>Export</Button> : <Locked feature="data_export" inline>Export</Locked>}
        {isAdmin && <>
        {canImport ? <Button variant="secondary" onClick={() => setImportOpen(true)}>Import CSV</Button> : <Locked feature="csv_import" inline>Import CSV</Locked>}
        <Button variant="secondary" onClick={() => setPromote(true)}>Promote</Button>
        <Button onClick={() => setAdd(true)}>Add student</Button>
        </>}
      </>} />
      <div className="mb-3 grid gap-2 sm:grid-cols-5">
        <Input placeholder="Name or admission no." value={filters.q} onChange={set("q")} />
        <Select value={filters.section} onChange={set("section")} placeholder="All sections" options={secOpts} />
        <Select value={filters.status} onChange={set("status")} placeholder="Active" options={["ACTIVE", "PASSED_OUT", "TRANSFERRED", "LEFT"].map((v) => ({ value: v, label: v.replace("_", " ").toLowerCase() }))} />
        <Select value={filters.fee_status} onChange={set("fee_status")} placeholder="Any fee status" options={[{ value: "PAID", label: "Paid" }, { value: "PARTIAL", label: "Partial" }, { value: "DEFAULTER", label: "Defaulter" }]} />
        <Select value={filters.attendance_band} onChange={set("attendance_band")} placeholder="Any attendance" options={[{ value: "LT75", label: "Below 75%" }, { value: "75_90", label: "75–90%" }, { value: "GT90", label: "Above 90%" }]} />
      </div>
      <Card pad={false}>
        <Table rows={data && rows(data)} onRow={async (s) => setDetail(await api(`students/${s.id}`))} columns={[
          { key: "admission_no", label: "Adm. no" },
          { key: "full_name", label: "Name", render: (s) => <span className="font-medium">{s.full_name}</span> },
          { key: "class", label: "Class", render: (s) => s.current?.section_label || "—" },
          { key: "roll", label: "Roll", render: (s) => s.current?.roll_number || "—" },
          { key: "status", label: "Status", render: (s) => <Chip value={s.status === "ACTIVE" ? "ACTIVE" : "DISABLED"}>{s.status.replace("_", " ").toLowerCase()}</Chip> },
          { key: "admission_date", label: "Admitted", render: (s) => date(s.admission_date) },
        ]} />
        <Pager data={data} page={page} onPage={setPage} />
      </Card>
      {isAdmin && <AddStudent open={add} onClose={() => setAdd(false)} secOpts={secOpts} onDone={() => { setAdd(false); reload(); }} />}
      <StudentDetail s={detail} onClose={() => setDetail(null)} isAdmin={isAdmin} onChange={async () => { setDetail(await api(`students/${detail.id}`)); reload(); }} />
      {isAdmin && <Promote open={promote} onClose={() => setPromote(false)} secOpts={secOpts} sessions={sessions ? rows(sessions) : []} onDone={() => { setPromote(false); reload(); }} />}
      {isAdmin && <ImportCsv open={importOpen} onClose={() => { setImportOpen(false); reload(); }} />}
    </>
  );
}

export async function downloadCsv(path, filename) {
  const res = await apiRaw(path, { raw: true });
  if (!res.ok) return alert((await res.json().catch(() => ({}))).detail || "Export failed");
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
}

function AddStudent({ open, onClose, secOpts, onDone }) {
  const blank = { full_name: "", admission_no: "", admission_date: new Date().toLocaleDateString("en-CA"), date_of_birth: "", gender: "", email: "", section: "", roll_number: "", guardians: [{ full_name: "", relation: "FATHER", email: "", phone: "" }] };
  const [f, setF] = useState(blank);
  const { busy, error, run } = useAction();
  const g = (i, k) => (e) => setF({ ...f, guardians: f.guardians.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)) });
  return (
    <Modal open={open} wide title="Add student" onClose={onClose} footer={<Button disabled={busy} onClick={() => run(async () => { await post("students", { ...f, date_of_birth: f.date_of_birth || null, guardians: f.guardians.filter((x) => x.email) }); setF(blank); onDone(); })}>Add student</Button>}>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Full name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Admission no."><Input value={f.admission_no} onChange={(e) => setF({ ...f, admission_no: e.target.value })} /></Field>
        <Field label="Admission date"><Input type="date" value={f.admission_date} onChange={(e) => setF({ ...f, admission_date: e.target.value })} /></Field>
        <Field label="Class & section"><Select value={f.section} onChange={(e) => setF({ ...f, section: e.target.value })} placeholder="Choose" options={secOpts} /></Field>
        <Field label="Roll number"><Input value={f.roll_number} onChange={(e) => setF({ ...f, roll_number: e.target.value })} /></Field>
        <Field label="Date of birth"><Input type="date" value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} /></Field>
        <Field label="Student email" hint="Optional for young children"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
      </div>
      <h4 className="mb-2 mt-4 text-sm font-semibold">Guardians</h4>
      <p className="mb-2 text-xs text-slate-500">Each guardian email becomes a Parent login linked to this child. A parent who already has a child here keeps one login.</p>
      {f.guardians.map((x, i) => (
        <div key={i} className="mb-2 grid gap-2 sm:grid-cols-4">
          <Input placeholder="Name" value={x.full_name} onChange={g(i, "full_name")} />
          <Select value={x.relation} onChange={g(i, "relation")} options={["FATHER", "MOTHER", "GUARDIAN"].map((r) => ({ value: r, label: r.toLowerCase() }))} />
          <Input placeholder="Email" type="email" value={x.email} onChange={g(i, "email")} />
          <Input placeholder="Phone / WhatsApp" value={x.phone} onChange={g(i, "phone")} />
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => setF({ ...f, guardians: [...f.guardians, { full_name: "", relation: "MOTHER", email: "", phone: "" }] })}>+ Guardian</Button>
      <div className="mt-3"><Alert>{error}</Alert></div>
    </Modal>
  );
}

function StudentDetail({ s, onClose, isAdmin, onChange }) {
  const { error, run } = useAction();
  if (!s) return null;
  return (
    <Modal open wide title={`${s.full_name} · ${s.admission_no}`} onClose={onClose} footer={isAdmin && s.status === "ACTIVE" && <>
      <Button variant="secondary" onClick={() => confirm("Mark as transferred?") && run(async () => (await post(`students/${s.id}/remove`, { outcome: "TRANSFERRED" }), onChange()))}>Transferred</Button>
      <Button variant="danger" onClick={() => confirm("Mark as left? Their login is disabled; history stays.") && run(async () => (await post(`students/${s.id}/remove`, { outcome: "LEFT" }), onChange()))}>Left school</Button>
    </>}>
      <Alert>{error}</Alert>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="text-sm">
          <h4 className="mb-1 font-semibold">Guardians</h4>
          {s.guardians.map((g) => <div key={g.id}>{g.full_name} ({g.relation.toLowerCase()}) · {g.email} · {g.phone}</div>)}
          {s.guardians.length === 0 && <div className="text-slate-500">None</div>}
        </div>
        <div className="text-sm">
          <h4 className="mb-1 font-semibold">Sessions</h4>
          {s.enrollments.map((e) => <div key={e.id}>{e.session_name}: {e.section_label}, roll {e.roll_number} · <Chip value={e.status === "ACTIVE" ? "ACTIVE" : "DISABLED"}>{e.status.toLowerCase()}</Chip></div>)}
        </div>
      </div>
    </Modal>
  );
}

function Promote({ open, onClose, secOpts, sessions, onDone }) {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState({ session: "", section: "", outcome: "PROMOTED" });
  const [list] = useApi(from ? `students?section=${from}&page_size=1` : null, [from]);
  const { busy, error, run } = useAction();
  return (
    <Modal open={open} title="Promote a section" onClose={onClose} footer={<Button disabled={busy || !list} onClick={() => run(async () => { const r = await post("students/promote", { from_section: from, to_session: to.session, to_section: to.section || null, outcome: to.outcome }); alert(`${r.moved} students moved.`); onDone(); })}>Run</Button>}>
      <div className="space-y-3">
        <Field label="From section (current session)"><Select value={from} onChange={(e) => setFrom(e.target.value)} placeholder="Choose" options={secOpts} /></Field>
        {list && <p className="text-xs text-slate-500">{list.count ?? 0} active students. Their current enrolment is locked; a new one is created.</p>}
        <Field label="Outcome"><Select value={to.outcome} onChange={(e) => setTo({ ...to, outcome: e.target.value })} options={[{ value: "PROMOTED", label: "Promote to next class" }, { value: "PASSED_OUT", label: "Passed out" }]} /></Field>
        <Field label="Into session"><Select value={to.session} onChange={(e) => setTo({ ...to, session: e.target.value })} placeholder="Choose" options={sessions.map((s) => ({ value: s.id, label: s.name }))} /></Field>
        {to.outcome === "PROMOTED" && <Field label="Into section" hint="Create the section first under Classes."><Select value={to.section} onChange={(e) => setTo({ ...to, section: e.target.value })} placeholder="Choose" options={secOpts} /></Field>}
        <Alert>{error}</Alert>
      </div>
    </Modal>
  );
}

function ImportCsv({ open, onClose }) {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [tpl] = useApi(open ? "students/import-template" : null, [open]);
  const { busy, error, run } = useAction();
  return (
    <Modal open={open} title="Import students from CSV" onClose={onClose} footer={<Button disabled={busy || !file} onClick={() => run(async () => { const form = new FormData(); form.append("file", file); setResult(await api("students/import", { method: "POST", form })); })}>{busy ? "Importing…" : "Import"}</Button>}>
      <p className="text-sm text-slate-600">Columns:</p>
      <code className="mb-3 block break-words rounded bg-slate-100 p-2 text-xs">{tpl?.columns?.join(",")}</code>
      <p className="mb-3 text-xs text-slate-500">Classes and sections are created when missing. Each guardian email gets a Parent login.</p>
      <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files[0])} />
      <div className="mt-3"><Alert>{error}</Alert></div>
      {result && <Alert tone={result.errors.length ? "warn" : "ok"}>{result.created} students added.{result.errors.map((e) => <div key={e.row}>Row {e.row}: {e.error}</div>)}</Alert>}
    </Modal>
  );
}
