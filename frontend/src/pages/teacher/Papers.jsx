import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, del, patch, post, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Locked, Modal, PageHeader, Select, Table, Textarea, cx, date, dateTime, useAction, useApi } from "../../components/ui";
import { EXAM_TYPES, QUESTION_TYPES, compressImage, downloadWord, printHtml, totalMarks } from "../../components/paper/paper";
import { PaperSheet, RichText } from "../../components/paper/PaperParts";
import { useFeature, useLive, useSession } from "../../session";

const STATUS_CHIP = { DRAFT: "INVITED", SUBMITTED: "PENDING", IN_PROGRESS: "TRIAL", RETURNED: "FAILED", READY: "ACTIVE" };
export const PaperStatus = ({ p }) => <Chip value={STATUS_CHIP[p.status]}>{p.status_label}</Chip>;

// ---------------------------------------------------------------- list
export default function Papers() {
  const enabled = useFeature("paper_vault");
  const navigate = useNavigate();
  const live = useLive("papers");
  const [data] = useApi(enabled ? "papers" : null, [enabled, live]);
  const [open, setOpen] = useState(false);
  if (!enabled) return (<><PageHeader title="Exam papers" /><Locked feature="paper_vault">Send exam papers for composition as photos, files or written in the app.</Locked></>);
  return (
    <>
      <PageHeader title="Exam papers" subtitle="Send your paper to the composition desk: take photos, upload files, or write it here. Once sent, it is sealed — only the Admin can open and print it."
        actions={<Button onClick={() => setOpen(true)}>+ New paper</Button>} />
      <Card pad={false}>
        <Table rows={data && rows(data)} empty="No papers yet." onRow={(p) => navigate(`/teacher/papers/${p.id}`)} columns={[
          { key: "title", label: "Paper", render: (p) => <div><div className="font-medium">{EXAM_TYPES[p.exam_type]}{p.title ? ` · ${p.title}` : ""}</div><div className="text-xs text-slate-500">{p.subject_name} · {p.section_label}</div></div> },
          { key: "kind", label: "Type", render: (p) => (p.kind === "UPLOAD" ? `📷 ${p.page_count} page${p.page_count === 1 ? "" : "s"}` : "📝 Written") },
          { key: "exam_date", label: "Exam date", render: (p) => date(p.exam_date) },
          { key: "status", label: "Status", render: (p) => <PaperStatus p={p} /> },
          { key: "updated_at", label: "Updated", render: (p) => dateTime(p.updated_at) },
        ]} />
      </Card>
      <NewPaper open={open} onClose={() => setOpen(false)} onCreated={(p) => navigate(`/teacher/papers/${p.id}`)} />
    </>
  );
}

function MetaFields({ f, setF, sections, subjects }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Class"><Select value={f.section} onChange={(e) => setF({ ...f, section: e.target.value })} placeholder="Choose" options={sections.map((s) => ({ value: s.id, label: s.label }))} /></Field>
      <Field label="Subject"><Select value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} placeholder="Choose" options={subjects.map((s) => ({ value: s.id, label: s.name }))} /></Field>
      <Field label="Exam"><Select value={f.exam_type} onChange={(e) => setF({ ...f, exam_type: e.target.value })} options={Object.entries(EXAM_TYPES).map(([v, l]) => ({ value: v, label: l }))} /></Field>
      <Field label="Title (optional)"><Input value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Chapters 1-3" /></Field>
      <Field label="Exam date"><Input type="date" value={f.exam_date || ""} onChange={(e) => setF({ ...f, exam_date: e.target.value })} /></Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Total marks"><Input type="number" min="0" value={f.total_marks ?? ""} onChange={(e) => setF({ ...f, total_marks: e.target.value })} /></Field>
        <Field label="Time (minutes)"><Input type="number" min="0" value={f.duration_minutes ?? ""} onChange={(e) => setF({ ...f, duration_minutes: e.target.value })} /></Field>
      </div>
    </div>
  );
}

function NewPaper({ open, onClose, onCreated }) {
  const [sections] = useApi(open ? "sections?mine=1" : null, [open]);
  const [subjects] = useApi(open ? "subjects" : null, [open]);
  const [mine] = useApi(open ? "timetable" : null, [open]); // the teacher's own lectures -> subject per class
  const [f, setF] = useState({ kind: "UPLOAD", section: "", subject: "", exam_type: "MONTHLY", title: "", exam_date: "", total_marks: "", duration_minutes: "" });
  const [problem, setProblem] = useState("");
  const { busy, error, run } = useAction();
  const subjectFor = (sectionId) => (mine || []).find((e) => e.section === Number(sectionId))?.subject || "";

  // Pre-fill: the first class you teach, and the subject you teach it (from your timetable).
  useEffect(() => {
    if (!open || !sections?.length || f.section) return;
    const sec = sections[0].id;
    setF((x) => ({ ...x, section: sec, subject: x.subject || subjectFor(sec) || subjects?.[0]?.id || "" }));
  }, [open, sections, subjects, mine]); // eslint-disable-line react-hooks/exhaustive-deps

  const setMeta = (next) => {
    // Changing the class picks the subject you teach there (you can still change it).
    if (next.section !== f.section && subjectFor(next.section)) next = { ...next, subject: subjectFor(next.section) };
    setF(next);
    setProblem("");
  };
  const create = () => {
    if (!sections?.length) return setProblem("You have no classes yet. Ask the Admin to assign you to a class or put you on the timetable.");
    if (!f.section || !f.subject) return setProblem("Choose the class and the subject first.");
    run(async () => onCreated(await post("papers", { ...f, exam_date: f.exam_date || null, total_marks: f.total_marks || null, duration_minutes: f.duration_minutes || null })));
  };
  return (
    <Modal open={open} wide title="New exam paper" onClose={onClose}
      footer={<Button disabled={busy} onClick={create}>{busy ? "Creating…" : f.kind === "UPLOAD" ? "Continue: add photos / files →" : "Continue: write the paper →"}</Button>}>
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        {[["UPLOAD", "📷", "Photos or files", "Take pictures of a handwritten paper with your camera, or pick photos, PDF or Word files from your phone or computer."],
          ["COMPOSED", "📝", "Write it here", "Build the paper in the app like in Word: sections, MCQs, true/false, short and long questions, marks. Download as Word or print."]].map(([v, icon, t, h]) => (
          <button key={v} type="button" onClick={() => setF({ ...f, kind: v })} className={cx("rounded-xl border-2 p-4 text-left transition", f.kind === v ? "border-indigo-600 bg-indigo-50 ring-2 ring-indigo-100" : "border-slate-200 hover:border-indigo-300")}>
            <div className="flex items-center justify-between"><span className="text-2xl">{icon}</span>{f.kind === v && <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white">SELECTED</span>}</div>
            <div className="mt-1 font-semibold">{t}</div><p className="mt-1 text-xs text-slate-600">{h}</p>
          </button>
        ))}
      </div>
      <MetaFields f={f} setF={setMeta} sections={sections || []} subjects={subjects || []} />
      {sections && !sections.length && <div className="mt-3"><Alert tone="warn">You are not assigned to any class yet, so a paper cannot be created. Ask the Admin to assign you (Teachers page) or put you on the timetable.</Alert></div>}
      <div className="mt-3 space-y-2"><Alert>{problem}</Alert><Alert>{error}</Alert></div>
    </Modal>
  );
}

// ---------------------------------------------------------------- one paper
export function PaperEditor() {
  const { id } = useParams();
  const navigate = useNavigate();
  const live = useLive("papers");
  const [p, reload, loadError] = useApi(`papers/${id}`, [live]);
  if (!p?.id) return <PageHeader title="Exam paper" subtitle={loadError || "Loading…"} />;
  if (p.sealed) return <Sealed p={p} />;
  return (
    <>
      <PageHeader title={`${EXAM_TYPES[p.exam_type]}${p.title ? ` · ${p.title}` : ""}`} subtitle={`${p.subject_name} · ${p.section_label}`}
        actions={<>
          <PaperStatus p={p} />
          {p.status === "DRAFT" && <Button variant="ghost" onClick={async () => { if (confirm("Delete this draft?")) { await del(`papers/${p.id}`); navigate("/teacher/papers"); } }}>Delete draft</Button>}
        </>} />
      {p.status === "RETURNED" && <div className="mb-3"><Alert tone="warn"><b>Returned by the Admin:</b> {p.admin_note}</Alert></div>}
      {p.kind === "UPLOAD" ? <><UploadPages p={p} reload={reload} /><MetaCard p={p} reload={reload} /></> : <Composer p={p} reload={reload} />}
      <SendBar p={p} reload={reload} />
    </>
  );
}

function Sealed({ p }) {
  const steps = [["SUBMITTED", "Sent"], ["IN_PROGRESS", "Being composed"], ["READY", "Ready / printed"]];
  const at = steps.findIndex(([s]) => s === p.status);
  return (
    <>
      <PageHeader title={`${EXAM_TYPES[p.exam_type]}${p.title ? ` · ${p.title}` : ""}`} subtitle={`${p.subject_name} · ${p.section_label}`} actions={<PaperStatus p={p} />} />
      <Card>
        <div className="flex items-center gap-3">
          <div className="text-3xl">🔒</div>
          <div><div className="font-semibold">This paper is sealed</div><p className="text-sm text-slate-600">To keep it confidential, nobody but the Admin can open or print it now — not even you. If changes are needed, the Admin will return it to you.</p></div>
        </div>
        <ol className="mt-5 flex flex-wrap gap-2">
          {steps.map(([s, l], i) => (
            <li key={s} className={cx("flex items-center gap-2 rounded-full px-3 py-1 text-sm", i <= at ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-500")}>{i <= at ? "✓" : "○"} {l}</li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-slate-500">Sent {dateTime(p.submitted_at)}{p.ready_at ? ` · ready ${dateTime(p.ready_at)}` : ""}</p>
      </Card>
    </>
  );
}

function SendBar({ p, reload }) {
  const [note, setNote] = useState(p.note_to_composer || "");
  const { busy, error, run } = useAction();
  return (
    <Card title="Send for composition" className="mt-4">
      <Field label="Note for the composer (optional)"><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Print 35 copies, two columns, include the diagram on page 2" /></Field>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button disabled={busy} onClick={() => confirm("After sending, the paper is sealed and you cannot view it again unless the Admin returns it. Send now?") && run(async () => { await patch(`papers/${p.id}`, { note_to_composer: note }); await post(`papers/${p.id}/submit`); reload(); })}>
          🔒 Seal and send to the Admin
        </Button>
        <span className="text-xs text-slate-500">Encrypted and visible only to the Admin's composition desk.</span>
      </div>
      <div className="mt-2"><Alert>{error}</Alert></div>
    </Card>
  );
}

// ---------------------------------------------------------------- photos / files
function PageThumb({ paperId, page }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    if (!page.content_type.startsWith("image/")) return undefined;
    let u;
    api(`papers/${paperId}/pages/${page.id}/file`, { raw: true }).then((r) => r.blob()).then((b) => { u = URL.createObjectURL(b); setUrl(u); });
    return () => u && URL.revokeObjectURL(u);
  }, [paperId, page.id, page.content_type]);
  if (url) return <img src={url} alt={page.original_name} className="h-40 w-full rounded object-cover" />;
  return <div className="flex h-40 w-full items-center justify-center rounded bg-slate-100 text-3xl">{page.content_type.includes("pdf") ? "📄" : page.content_type.includes("word") ? "📝" : "🖼"}</div>;
}

function UploadPages({ p, reload }) {
  const camera = useRef(null);
  const gallery = useRef(null);
  const { busy, error, run } = useAction();
  const upload = (fileList) =>
    run(async () => {
      const form = new FormData();
      for (const f of fileList) form.append("files", await compressImage(f));
      await api(`papers/${p.id}/pages`, { method: "POST", form });
      reload();
    });
  const move = (i, d) => run(async () => { const ids = p.pages.map((x) => x.id); [ids[i], ids[i + d]] = [ids[i + d], ids[i]]; await post(`papers/${p.id}/pages/order`, { ids }); reload(); });
  return (
    <Card title={`Pages (${p.pages?.length || 0})`}>
      <div className="mb-4 flex flex-wrap gap-2">
        <Button onClick={() => camera.current.click()} disabled={busy}>📷 Take photo</Button>
        <Button variant="secondary" onClick={() => gallery.current.click()} disabled={busy}>🖼 Choose from gallery / files</Button>
        <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => e.target.files.length && upload(e.target.files)} />
        <input ref={gallery} type="file" multiple accept="image/*,application/pdf,.pdf,.doc,.docx" className="hidden" onChange={(e) => e.target.files.length && upload(e.target.files)} />
        {busy && <span className="self-center text-sm text-slate-500">Uploading…</span>}
      </div>
      <p className="mb-3 text-xs text-slate-500">Photograph each page flat and in good light. Large photos are reduced automatically. PDF and Word files are accepted too (up to 15 MB each, 40 pages).</p>
      <Alert>{error}</Alert>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {(p.pages || []).map((pg, i) => (
          <div key={pg.id} className="rounded-lg border border-slate-200 p-2">
            <PageThumb paperId={p.id} page={pg} />
            <div className="mt-1 truncate text-xs text-slate-600">Page {i + 1} · {pg.original_name}</div>
            <div className="mt-1 flex gap-1">
              <Button size="sm" variant="ghost" disabled={i === 0} onClick={() => move(i, -1)}>←</Button>
              <Button size="sm" variant="ghost" disabled={i === p.pages.length - 1} onClick={() => move(i, 1)}>→</Button>
              <Button size="sm" variant="ghost" className="ml-auto text-rose-600" onClick={() => run(async () => (await del(`papers/${p.id}/pages/${pg.id}`), reload()))}>✕</Button>
            </div>
          </div>
        ))}
        {!p.pages?.length && <div className="col-span-full rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">No pages yet. Take a photo or choose files.</div>}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- written in the app
const newQuestion = (type) => ({ type, text: "", marks: type === "LONG" ? 5 : type === "SHORT" ? 2 : 1, ...(type === "MCQ" ? { options: ["", "", "", ""] } : {}) });

function Composer({ p, reload }) {
  const { school } = useSession();
  const [content, setContent] = useState(p.content?.sections?.length ? p.content : { sections: [{ title: "Section A", instructions: "", questions: [] }] });
  const [tab, setTab] = useState("write");
  const [saved, setSaved] = useState("Saved");
  const first = useRef(true);
  // Autosave 1.5 s after the last change (encrypted on the server).
  useEffect(() => {
    if (first.current) { first.current = false; return undefined; }
    setSaved("Saving…");
    const t = setTimeout(() => patch(`papers/${p.id}`, { content }).then(() => setSaved("Saved")).catch((e) => setSaved(`Not saved: ${e.message}`)), 1500);
    return () => clearTimeout(t);
  }, [content, p.id]);

  const meta = { ...p };
  const setSection = (si, s) => setContent({ ...content, sections: content.sections.map((x, i) => (i === si ? s : x)) });
  const setQ = (si, qi, q) => setSection(si, { ...content.sections[si], questions: content.sections[si].questions.map((x, i) => (i === qi ? q : x)) });
  const moveQ = (si, qi, d) => { const qs = [...content.sections[si].questions]; [qs[qi], qs[qi + d]] = [qs[qi + d], qs[qi]]; setSection(si, { ...content.sections[si], questions: qs }); };

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {[["write", "✏️ Write"], ["preview", "👁 Preview"]].map(([v, l]) => (
          <button key={v} onClick={() => setTab(v)} className={cx("rounded-lg px-3 py-1.5 text-sm font-medium", tab === v ? "bg-indigo-600 text-white" : "bg-white text-slate-600 ring-1 ring-slate-200")}>{l}</button>
        ))}
        <span className="text-sm text-slate-500">Total: <b>{totalMarks(content)}</b> marks · {saved}</span>
        <div className="ml-auto flex gap-2">
          <Button variant="secondary" onClick={() => downloadWord(meta, content, school?.name)}>⬇ Word (.docx)</Button>
          <Button variant="secondary" onClick={() => printHtml(document.getElementById("paper-sheet").outerHTML, { title: p.subject_name })}>🖨 Print / PDF</Button>
        </div>
      </div>
      <div className={tab === "preview" ? "" : "hidden"}><div id="paper-sheet"><PaperSheet meta={meta} content={content} schoolName={school?.name} /></div></div>
      {tab === "write" && (
        <div className="space-y-4">
          {content.sections.map((s, si) => (
            <Card key={si} title={`Section ${si + 1}`} actions={content.sections.length > 1 && <Button size="sm" variant="ghost" onClick={() => confirm("Remove this section?") && setContent({ ...content, sections: content.sections.filter((_, i) => i !== si) })}>Remove section</Button>}>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Section heading"><Input value={s.title} onChange={(e) => setSection(si, { ...s, title: e.target.value })} placeholder="e.g. Section A: Objective" /></Field>
                <Field label="Instructions"><Input value={s.instructions || ""} onChange={(e) => setSection(si, { ...s, instructions: e.target.value })} placeholder="e.g. Attempt all questions." /></Field>
              </div>
              <div className="mt-4 space-y-3">
                {s.questions.map((q, qi) => (
                  <div key={qi} className="rounded-lg border border-slate-200 bg-slate-50/50 p-3">
                    <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-700">Q{content.sections.slice(0, si).reduce((n, x) => n + x.questions.length, 0) + qi + 1} · {QUESTION_TYPES[q.type]}</span>
                      <label className="flex items-center gap-1">Marks <input type="number" min="0" step="0.5" value={q.marks} onChange={(e) => setQ(si, qi, { ...q, marks: e.target.value })} className="w-16 rounded border border-slate-300 px-1 py-0.5" /></label>
                      <div className="ml-auto flex gap-1">
                        <Button size="sm" variant="ghost" disabled={qi === 0} onClick={() => moveQ(si, qi, -1)}>↑</Button>
                        <Button size="sm" variant="ghost" disabled={qi === s.questions.length - 1} onClick={() => moveQ(si, qi, 1)}>↓</Button>
                        <Button size="sm" variant="ghost" className="text-rose-600" onClick={() => setSection(si, { ...s, questions: s.questions.filter((_, i) => i !== qi) })}>✕</Button>
                      </div>
                    </div>
                    <RichText value={q.text} onChange={(v) => setQ(si, qi, { ...q, text: v })} placeholder={q.type === "FILL" ? "Use ______ for the blank" : "Type the question…"} />
                    {q.type === "MCQ" && (
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {q.options.map((o, oi) => (
                          <div key={oi} className="flex items-center gap-1">
                            <span className="w-6 text-sm text-slate-500">({"abcdefgh"[oi]})</span>
                            <Input value={o.replace(/<[^>]+>/g, "")} onChange={(e) => setQ(si, qi, { ...q, options: q.options.map((x, i) => (i === oi ? e.target.value : x)) })} />
                          </div>
                        ))}
                        {q.options.length < 6 && <Button size="sm" variant="ghost" onClick={() => setQ(si, qi, { ...q, options: [...q.options, ""] })}>+ Option</Button>}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {Object.entries(QUESTION_TYPES).map(([t, l]) => <Button key={t} size="sm" variant="secondary" onClick={() => setSection(si, { ...s, questions: [...s.questions, newQuestion(t)] })}>+ {l}</Button>)}
              </div>
            </Card>
          ))}
          <Button variant="secondary" onClick={() => setContent({ ...content, sections: [...content.sections, { title: `Section ${String.fromCharCode(65 + content.sections.length)}`, instructions: "", questions: [] }] })}>+ Add section</Button>
        </div>
      )}
      <MetaCard p={p} reload={reload} />
    </>
  );
}

function MetaCard({ p, reload }) {
  const [sections] = useApi("sections?mine=1");
  const [subjects] = useApi("subjects");
  const [f, setF] = useState({ section: p.section, subject: p.subject, exam_type: p.exam_type, title: p.title, exam_date: p.exam_date || "", total_marks: p.total_marks ?? "", duration_minutes: p.duration_minutes ?? "" });
  const { busy, error, run } = useAction();
  return (
    <Card title="Paper details" className="mt-4">
      <MetaFields f={f} setF={setF} sections={sections || []} subjects={subjects || []} />
      <div className="mt-3 flex items-center gap-3"><Button variant="secondary" disabled={busy} onClick={() => run(async () => { await patch(`papers/${p.id}`, { ...f, exam_date: f.exam_date || null, total_marks: f.total_marks || null, duration_minutes: f.duration_minutes || null }); reload(); })}>Save details</Button><Alert>{error}</Alert></div>
    </Card>
  );
}

