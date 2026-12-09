import { useEffect, useState } from "react";
import { del, get, patch, post, put, rows } from "../../api";
import { Alert, Button, Card, Chip, Input, Modal, PageHeader, Select, useAction, useApi } from "../../components/ui";

export default function Classes() {
  const [sessions, reloadS] = useApi("sessions");
  const [classes, reloadC] = useApi("classes");
  const [subjects, reloadSub] = useApi("subjects");
  const [campuses] = useApi("campuses");
  const [teachers] = useApi("teachers?page_size=500");
  const { error, run } = useAction();
  const [s, setS] = useState({ name: "", start_date: "", end_date: "" });
  const [c, setC] = useState({ name: "", order: "", campus: "", sections: "A" });
  const [subjectsFor, setSubjectsFor] = useState(null); // section being edited
  const [sec, setSec] = useState({});
  const [sub, setSub] = useState("");
  const campusList = campuses ? rows(campuses) : [];

  return (
    <>
      <PageHeader title="Classes & subjects" subtitle="Each academic session is a separate, locked snapshot, so promotion never overwrites last year." />
      <Alert>{error}</Alert>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Academic sessions">
          <form className="mb-3 space-y-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("sessions", { ...s, is_current: !rows(sessions).some((x) => x.is_current) }), setS({ name: "", start_date: "", end_date: "" }), reloadS())); }}>
            <Input placeholder="2026-2027" value={s.name} onChange={(e) => setS({ ...s, name: e.target.value })} />
            <div className="flex gap-2"><Input type="date" value={s.start_date} onChange={(e) => setS({ ...s, start_date: e.target.value })} /><Input type="date" value={s.end_date} onChange={(e) => setS({ ...s, end_date: e.target.value })} /></div>
            <Button size="sm">Add session</Button>
          </form>
          <ul className="space-y-1 text-sm">
            {sessions && rows(sessions).map((x) => (
              <li key={x.id} className="flex items-center justify-between">
                <span>{x.name} {x.is_current && <Chip value="ACTIVE">Current</Chip>}</span>
                {!x.is_current && <Button size="sm" variant="ghost" onClick={() => run(async () => (await patch(`sessions/${x.id}`, { is_current: true }), reloadS()))}>Make current</Button>}
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Classes and sections" className="lg:col-span-2">
          <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("classes", { name: c.name, order: Number(c.order) || 0, campus: c.campus || campusList[0]?.id, sections: c.sections || "A" }), setC({ name: "", order: "", campus: c.campus, sections: "A" }), reloadC())); }}>
            <Input placeholder="Class name, e.g. Class 5" value={c.name} onChange={(e) => setC({ ...c, name: e.target.value })} />
            <Input placeholder="Order" type="number" className="w-24" value={c.order} onChange={(e) => setC({ ...c, order: e.target.value })} />
            <Input placeholder="Sections, e.g. A, B" className="w-40" value={c.sections} onChange={(e) => setC({ ...c, sections: e.target.value })} title="Sections are created with the class" />
            {campusList.length > 1 && <Select value={c.campus} onChange={(e) => setC({ ...c, campus: e.target.value })} options={campusList.map((x) => ({ value: x.id, label: x.name }))} />}
            <Button>Add class</Button>
          </form>
          <div className="divide-y divide-slate-100">
            {classes && rows(classes).map((cl) => (
              <div key={cl.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="w-32 font-medium"><InlineName value={cl.name} title="Rename class" onSave={(name) => run(async () => (await patch(`classes/${cl.id}`, { name }), reloadC()))} /></span>
                {cl.sections.map((x) => (
                  <span key={x.id} className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white py-0.5 pl-2 pr-1 text-xs">
                    <b><InlineName value={x.name} title="Rename section (e.g. A → Blue)" onSave={(name) => run(async () => (await patch(`sections/${x.id}`, { name }), reloadC()))} /></b>
                    <button type="button" className="rounded-full bg-indigo-50 px-1.5 py-0.5 text-[11px] text-indigo-700 hover:bg-indigo-100" onClick={() => setSubjectsFor({ ...x, label: `${cl.name}-${x.name}` })}>Subjects & teachers</button>
                    <a className="rounded-full bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-600 hover:bg-slate-100" href={`/admin/timetable?section=${x.id}`}>Timetable</a>
                    <select className="rounded-full bg-slate-50 px-1 py-0.5 text-xs outline-none" title="Class in-charge" value={x.incharge || ""}
                      onChange={(e) => run(async () => (await patch(`sections/${x.id}`, { incharge: e.target.value || null }), reloadC()))}>
                      <option value="">In-charge: none</option>
                      {(teachers ? rows(teachers) : []).filter((t) => t.status !== "DISABLED").map((t) => <option key={t.id} value={t.id}>In-charge: {t.full_name}</option>)}
                    </select>
                    <button type="button" title="Delete section (only when it has no students)" className="rounded-full px-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      onClick={() => confirm(`Delete section ${cl.name}-${x.name}? Its timetable and subject teachers are removed too.`) && run(async () => (await del(`sections/${x.id}`), reloadC()))}>×</button>
                  </span>
                ))}
                <form className="ml-auto flex gap-1" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("sections", { class_level: cl.id, name: sec[cl.id] }), setSec({ ...sec, [cl.id]: "" }), reloadC())); }}>
                  <Input className="w-24" placeholder="Section" value={sec[cl.id] || ""} onChange={(e) => setSec({ ...sec, [cl.id]: e.target.value })} />
                  <Button size="sm" variant="secondary">Add</Button>
                </form>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Subjects">
          <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("subjects", { name: sub }), setSub(""), reloadSub())); }}>
            <Input placeholder="Mathematics" value={sub} onChange={(e) => setSub(e.target.value)} />
            <Button>Add</Button>
          </form>
          <div className="flex flex-wrap gap-1.5">
            {subjects && rows(subjects).map((x) => (
              <span key={x.id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs">{x.name}<button className="text-slate-400 hover:text-rose-600" onClick={() => run(async () => (await del(`subjects/${x.id}`), reloadSub()))}>×</button></span>
            ))}
          </div>
        </Card>
      </div>
      <SubjectTeachers section={subjectsFor} onClose={() => setSubjectsFor(null)} subjects={subjects ? rows(subjects) : []} teachers={teachers ? rows(teachers) : []} />
    </>
  );
}

/** Which teacher teaches which subject in this class (used by attendance rules, papers and timetable auto-fill). */
function SubjectTeachers({ section, onClose, subjects, teachers }) {
  const [pairs, setPairs] = useState(null);
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!section) return;
    setPairs(null);
    get(`sections/${section.id}/teachers`).then((r) => setPairs(r.map((p) => ({ subject: p.subject, teacher: p.teacher, lessons_per_week: p.lessons_per_week ?? "" }))));
  }, [section]);
  if (!section) return null;
  const list = pairs || [];
  return (
    <Modal open wide title={`Subjects & teachers · ${section.label}`} onClose={onClose}
      footer={<Button disabled={busy || !pairs} onClick={() => run(async () => { await put(`sections/${section.id}/teachers`, { pairs: list.filter((p) => p.subject && p.teacher).map((p) => ({ ...p, lessons_per_week: p.lessons_per_week === "" ? null : Number(p.lessons_per_week) })) }); onClose(); })}>Save</Button>}>
      <p className="mb-3 text-sm text-slate-600">Who teaches each subject in this class, and how many lectures a week (leave empty to share the periods evenly). With the automatic timetable on, the week fills as soon as you save.</p>
      {!pairs ? <p className="text-sm text-slate-500">Loading…</p> : (
        <div className="space-y-2">
          {list.map((p, i) => (
            <div key={i} className="flex gap-2">
              <Select value={p.subject} onChange={(e) => setPairs(list.map((x, j) => (j === i ? { ...x, subject: Number(e.target.value) } : x)))} placeholder="Subject" options={subjects.map((s) => ({ value: s.id, label: s.name }))} />
              <Select value={p.teacher} onChange={(e) => setPairs(list.map((x, j) => (j === i ? { ...x, teacher: Number(e.target.value) } : x)))} placeholder="Teacher" options={teachers.filter((t) => t.status !== "DISABLED").map((t) => ({ value: t.id, label: t.full_name }))} />
              <input type="number" min="1" max="40" className="input w-28" placeholder="per week" title="Lectures a week (empty = share evenly)" value={p.lessons_per_week ?? ""} onChange={(e) => setPairs(list.map((x, j) => (j === i ? { ...x, lessons_per_week: e.target.value } : x)))} />
              <Button variant="ghost" onClick={() => setPairs(list.filter((_, j) => j !== i))}>✕</Button>
            </div>
          ))}
          <Button size="sm" variant="secondary" onClick={() => setPairs([...list, { subject: "", teacher: "" }])}>+ Add subject</Button>
        </div>
      )}
      <div className="mt-3"><Alert>{error}</Alert></div>
    </Modal>
  );
}

/** Click to rename; Enter or clicking away saves, Esc cancels. */
function InlineName({ value, onSave, title }) {
  const [edit, setEdit] = useState(null);
  if (edit === null)
    return (
      <button type="button" title={title} onClick={() => setEdit(value)} className="group inline-flex items-center gap-1 rounded px-0.5 hover:bg-indigo-50">
        {value}<span className="text-[10px] text-slate-300 group-hover:text-indigo-500">✎</span>
      </button>
    );
  const done = (save) => {
    const v = edit.trim();
    setEdit(null);
    if (save && v && v !== value) onSave(v);
  };
  return (
    <input autoFocus className="w-24 rounded border border-indigo-400 px-1 py-0.5 text-xs font-semibold outline-none" value={edit}
      onChange={(e) => setEdit(e.target.value)} onBlur={() => done(true)}
      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); done(true); } if (e.key === "Escape") done(false); }} />
  );
}
