import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, post, qs, rows } from "../../api";
import { Alert, Button, Card, Field, Locked, Modal, PageHeader, Select, Table, Textarea, date, dateTime, useAction, useApi } from "../../components/ui";
import { EXAM_TYPES, downloadWord, printHtml } from "../../components/paper/paper";
import { PaperSheet } from "../../components/paper/PaperParts";
import { useFeature, useLive, useSession } from "../../session";
import { PaperStatus } from "../teacher/Papers";

/** Composition desk: every paper teachers have sent. Opening, downloading and printing are logged. */
export default function PaperDesk() {
  const enabled = useFeature("paper_vault");
  const navigate = useNavigate();
  const live = useLive("papers");
  const [status, setStatus] = useState("");
  const [data] = useApi(enabled ? `papers${qs({ status })}` : null, [enabled, status, live]);
  if (!enabled) return (<><PageHeader title="Exam papers" /><Locked feature="paper_vault" /></>);
  const list = data ? rows(data) : null;
  const waiting = (list || []).filter((p) => p.status === "SUBMITTED").length;
  return (
    <>
      <PageHeader title="Exam papers · composition desk" subtitle="Papers sent by teachers. They are sealed from the teacher; every view, download and print is logged."
        actions={<div className="w-52"><Select value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All papers" options={[["SUBMITTED", "New (sent)"], ["IN_PROGRESS", "Being composed"], ["RETURNED", "Returned"], ["READY", "Ready"]].map(([v, l]) => ({ value: v, label: l }))} /></div>} />
      {waiting > 0 && <div className="mb-3"><Alert tone="info">{waiting} new paper{waiting > 1 ? "s" : ""} waiting for composition.</Alert></div>}
      <Card pad={false}>
        <Table rows={list} empty="No papers sent yet." onRow={(p) => navigate(`/admin/papers/${p.id}`)} columns={[
          { key: "paper", label: "Paper", render: (p) => <div><div className="font-medium">{EXAM_TYPES[p.exam_type]}{p.title ? ` · ${p.title}` : ""}</div><div className="text-xs text-slate-500">{p.subject_name} · {p.section_label}</div></div> },
          { key: "teacher_name", label: "Teacher" },
          { key: "kind", label: "Type", render: (p) => (p.kind === "UPLOAD" ? `📷 ${p.page_count} page${p.page_count === 1 ? "" : "s"}` : "📝 Written") },
          { key: "exam_date", label: "Exam date", render: (p) => date(p.exam_date) },
          { key: "submitted_at", label: "Sent", render: (p) => dateTime(p.submitted_at) },
          { key: "status", label: "Status", render: (p) => <PaperStatus p={p} /> },
        ]} />
      </Card>
    </>
  );
}

function PageView({ paperId, page, index, onLoaded }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    let u;
    api(`papers/${paperId}/pages/${page.id}/file`, { raw: true }).then((r) => r.blob()).then((b) => { u = URL.createObjectURL(b); setUrl(u); onLoaded?.(page.id, u); });
    return () => u && URL.revokeObjectURL(u);
  }, [paperId, page.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const isImg = page.content_type.startsWith("image/");
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-2">
      <div className="mb-1 flex items-center justify-between text-xs text-slate-600">
        <span>Page {index + 1} · {page.original_name}</span>
        <button className="text-indigo-700 hover:underline" onClick={async () => {
          const r = await api(`papers/${paperId}/pages/${page.id}/file?download=1`, { raw: true });
          const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(await r.blob()), download: page.original_name });
          a.click();
        }}>Download</button>
      </div>
      {isImg ? (url ? <img src={url} alt="" className="w-full rounded" /> : <div className="h-64 animate-pulse rounded bg-slate-100" />)
        : page.content_type.includes("pdf") && url ? <iframe src={url} title={page.original_name} className="h-96 w-full rounded" />
          : <div className="flex h-40 items-center justify-center rounded bg-slate-50 text-sm text-slate-500">📝 Word file — use Download</div>}
    </div>
  );
}

export function PaperDeskDetail() {
  const { id } = useParams();
  const { user, school } = useSession();
  const live = useLive("papers");
  const [p, reload, err] = useApi(`papers/${id}`, [live]);
  const [returning, setReturning] = useState(false);
  const [note, setNote] = useState("");
  const finalInput = useRef(null);
  const urls = useRef({});
  const { busy, error, run } = useAction();
  if (!p?.id) return <PageHeader title="Exam paper" subtitle={err || "Loading…"} />;

  const stamp = `${user?.full_name || user?.email} · ${new Date().toLocaleString()}`;
  const logPrint = (detail) => post(`papers/${p.id}/log`, { action: "PRINT", detail });
  const printPages = () => {
    const imgs = (p.pages || []).filter((pg) => pg.content_type.startsWith("image/") && urls.current[pg.id]);
    if (!imgs.length) return alert("Only photo pages can be printed here; download PDF / Word files to print them.");
    printHtml(imgs.map((pg) => `<img src="${urls.current[pg.id]}"><div class="page-break"></div>`).join(""), { title: p.subject_name, watermark: `CONFIDENTIAL · ${stamp}` });
    logPrint(`${imgs.length} photo pages`);
  };
  const act = (path, body) => run(async () => { await post(`papers/${p.id}/${path}`, body); reload(); });

  return (
    <>
      <PageHeader title={`${EXAM_TYPES[p.exam_type]}${p.title ? ` · ${p.title}` : ""}`} subtitle={`${p.subject_name} · ${p.section_label} · by ${p.teacher_name}`}
        actions={<>
          <PaperStatus p={p} />
          {p.status === "SUBMITTED" && <Button disabled={busy} onClick={() => act("start")}>Start composing</Button>}
          {["SUBMITTED", "IN_PROGRESS", "READY"].includes(p.status) && <Button variant="secondary" onClick={() => setReturning(true)}>Return to teacher</Button>}
          {["SUBMITTED", "IN_PROGRESS"].includes(p.status) && <Button disabled={busy} onClick={() => act("ready")}>✓ Mark ready</Button>}
        </>} />
      <Alert>{error}</Alert>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Details">
          <dl className="space-y-1.5 text-sm">
            {[["Exam date", date(p.exam_date)], ["Total marks", p.total_marks ?? "—"], ["Time", p.duration_minutes ? `${p.duration_minutes} min` : "—"], ["Sent", dateTime(p.submitted_at)], ["Type", p.kind === "UPLOAD" ? "Photos / files" : "Written in the app"]].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3"><dt className="text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>
            ))}
          </dl>
          {p.note_to_composer && <div className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900"><b>Teacher's note:</b> {p.note_to_composer}</div>}
          {p.admin_note && p.status === "RETURNED" && <div className="mt-3 rounded-lg bg-rose-50 p-3 text-sm text-rose-900"><b>Returned:</b> {p.admin_note}</div>}
        </Card>
        <Card title="Final typed paper" className="lg:col-span-2">
          {p.composed_name ? (
            <div className="flex items-center gap-3 text-sm">📄 <b>{p.composed_name}</b>
              <Button size="sm" variant="secondary" onClick={async () => { const r = await api(`papers/${p.id}/final/file`, { raw: true }); Object.assign(document.createElement("a"), { href: URL.createObjectURL(await r.blob()), download: p.composed_name }).click(); }}>Download</Button>
            </div>
          ) : <p className="text-sm text-slate-500">Upload the typed version (Word / PDF) when it is composed. It is stored encrypted.</p>}
          {!["DRAFT", "RETURNED"].includes(p.status) && (
            <>
              <input ref={finalInput} type="file" className="hidden" accept=".doc,.docx,.pdf,image/*" onChange={(e) => e.target.files[0] && run(async () => { const f = new FormData(); f.append("file", e.target.files[0]); await api(`papers/${p.id}/final`, { method: "POST", form: f }); reload(); })} />
              <Button className="mt-3" size="sm" variant="secondary" onClick={() => finalInput.current.click()}>⬆ {p.composed_name ? "Replace" : "Upload"} typed paper</Button>
            </>
          )}
        </Card>
      </div>

      {p.kind === "UPLOAD" ? (
        <Card title={`Pages (${p.pages?.length || 0})`} className="mt-4" actions={<Button size="sm" onClick={printPages}>🖨 Print photo pages</Button>}>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {(p.pages || []).map((pg, i) => <PageView key={pg.id} paperId={p.id} page={pg} index={i} onLoaded={(pid, u) => (urls.current[pid] = u)} />)}
          </div>
        </Card>
      ) : (
        <Card title="Written paper" className="mt-4" actions={<>
          <Button size="sm" variant="secondary" onClick={() => { downloadWord(p, p.content, school?.name); post(`papers/${p.id}/log`, { action: "DOWNLOAD", detail: "Word export" }); }}>⬇ Word (.docx)</Button>
          <Button size="sm" onClick={() => { printHtml(document.getElementById("desk-sheet").outerHTML, { title: p.subject_name, watermark: `CONFIDENTIAL · ${stamp}` }); logPrint("written paper"); }}>🖨 Print / PDF</Button>
        </>}>
          <div id="desk-sheet"><PaperSheet meta={p} content={p.content || { sections: [] }} schoolName={school?.name} /></div>
        </Card>
      )}

      <Card title="Access log" className="mt-4" pad={false}>
        <Table rows={p.access_log} rowKey={(a) => `${a.at}-${a.action}`} columns={[
          { key: "at", label: "When", render: (a) => dateTime(a.at) },
          { key: "user", label: "Who" },
          { key: "action", label: "Action" },
          { key: "detail", label: "Detail" },
        ]} />
      </Card>

      <Modal open={returning} title="Return to the teacher" onClose={() => setReturning(false)} footer={<Button disabled={busy || !note.trim()} onClick={() => run(async () => { await post(`papers/${p.id}/return`, { note }); setReturning(false); setNote(""); reload(); })}>Return</Button>}>
        <Field label="What should the teacher change?"><Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Page 2 is blurry, please retake it" /></Field>
        <p className="mt-2 text-xs text-slate-500">The teacher can open and edit the paper again until they re-send it.</p>
      </Modal>
    </>
  );
}
