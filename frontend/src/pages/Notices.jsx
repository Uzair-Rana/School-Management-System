import { useEffect, useState } from "react";
import { del, post, rows } from "../api";
import { Alert, Button, Card, Field, Input, Modal, PageHeader, Pager, Textarea, cx, dateTime, useAction, useApi } from "../components/ui";
import { useLive, useSession } from "../session";

const AUDIENCES = [["PARENTS", "👪 Parents"], ["TEACHERS", "🧑‍🏫 Teachers"], ["STUDENTS", "🎒 Students"]];
const CHANNELS = [["WHATSAPP", "🟢 WhatsApp"], ["SMS", "✉️ SMS"], ["EMAIL", "📧 Email"]];
const LABEL = Object.fromEntries([...AUDIENCES, ...CHANNELS]);

/** Notices for everyone; with `manage`, the composer. The Owner chooses extra channels (WhatsApp / SMS /
 *  email); channels the Owner set to auto-send apply to every notice, the Admin's included. */
export default function Notices({ manage }) {
  const { user } = useSession();
  const isOwner = user?.role === "OWNER";
  const [page, setPage] = useState(1);
  const live = useLive("notices");
  const [data, reload] = useApi(`notices?page=${page}`, [page, live]);
  const [open, setOpen] = useState(false);
  const { run } = useAction();

  return (
    <>
      <PageHeader
        title={isOwner ? "Announcements" : "Notices"}
        subtitle={manage ? (isOwner ? "Send a message to parents, teachers and students: in the app, and by WhatsApp, SMS or email." : "Post notices in the app. Channels the Owner set to auto-send apply too.") : ""}
        actions={manage && <Button onClick={() => setOpen(true)}>{isOwner ? "New announcement" : "New notice"}</Button>}
      />
      <div className="space-y-3">
        {data && rows(data).length === 0 && <Card>Nothing posted yet.</Card>}
        {data && rows(data).map((n) => (
          <Card key={n.id} title={n.title} actions={manage && <Button size="sm" variant="ghost" onClick={() => confirm("Delete this notice? Messages already sent stay delivered.") && run(async () => (await del(`notices/${n.id}`), reload()))}>Delete</Button>}>
            <p className="whitespace-pre-wrap text-sm text-slate-700">{n.body}</p>
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
              <span>{dateTime(n.created_at)} · {n.created_by_name || "School"}</span>
              {(n.audiences || []).map((a) => <span key={a} className="rounded-full bg-slate-100 px-2 py-0.5">{LABEL[a]}</span>)}
              <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-indigo-700">📱 In app</span>
              {(n.channels || []).map((c) => <span key={c} className="rounded-full bg-emerald-50 px-2 py-0.5 text-emerald-700">{LABEL[c]}</span>)}
              {manage && <span>· reached {n.recipient_count} people{n.messages_sent ? `, ${n.messages_sent} messages sent` : ""}</span>}
            </div>
          </Card>
        ))}
        {data && <Card pad={false}><Pager data={data} page={page} onPage={setPage} /></Card>}
      </div>
      {manage && <Composer open={open} onClose={() => setOpen(false)} isOwner={isOwner} onSent={() => (setOpen(false), setPage(1), reload())} />}
    </>
  );
}

function Composer({ open, onClose, isOwner, onSent }) {
  const blank = { title: "", body: "", audiences: ["PARENTS", "TEACHERS", "STUDENTS"], channels: [], sections: [] };
  const [f, setF] = useState(blank);
  const [count, setCount] = useState(null);
  const [policies] = useApi(open ? "channel-policies" : null, [open]);
  const [sections] = useApi(open ? "sections" : null, [open]);
  const { busy, error, run } = useAction();
  const auto = (policies || []).filter((p) => p.enabled && p.auto_send_notices).map((p) => p.channel);
  const blocked = (policies || []).filter((p) => !p.enabled).map((p) => p.channel);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => post("notices/preview", { audiences: f.audiences, sections: f.sections }).then((r) => setCount(r.recipients)).catch(() => setCount(null)), 250);
    return () => clearTimeout(t);
  }, [open, f.audiences, f.sections]);

  const toggle = (k, v) => setF({ ...f, [k]: f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v] });
  return (
    <Modal open={open} wide title={isOwner ? "New announcement" : "New notice"} onClose={onClose}
      footer={<Button disabled={busy || !f.title || !f.body || !f.audiences.length} onClick={() => run(async () => { await post("notices", { ...f, channels: isOwner ? f.channels : [] }); setF(blank); onSent(); })}>
        {busy ? "Sending…" : `Send to ${count ?? "…"} people`}
      </Button>}>
      <div className="space-y-4">
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Sports day on Friday" /></Field>
        <Field label="Message"><Textarea value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
        <div>
          <div className="mb-1 text-xs font-medium text-slate-600">Send to</div>
          <div className="flex flex-wrap gap-2">
            {AUDIENCES.map(([v, l]) => (
              <button key={v} type="button" onClick={() => toggle("audiences", v)} className={cx("rounded-full border px-3 py-1.5 text-sm", f.audiences.includes(v) ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 text-slate-600")}>{f.audiences.includes(v) ? "✓ " : ""}{l}</button>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1 text-xs font-medium text-slate-600">Only these classes (optional)</div>
          <div className="flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
            {(sections || []).map((s) => (
              <button key={s.id} type="button" onClick={() => toggle("sections", s.id)} className={cx("rounded border px-2 py-0.5 text-xs", f.sections.includes(s.id) ? "border-indigo-500 bg-indigo-50 text-indigo-700" : "border-slate-200 text-slate-600")}>{s.label}</button>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1 text-xs font-medium text-slate-600">Also send by</div>
          <div className="flex flex-wrap gap-2">
            <span className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-sm text-indigo-700">📱 In app (always)</span>
            {CHANNELS.map(([v, l]) => {
              const isAuto = auto.includes(v);
              const off = blocked.includes(v);
              const on = isAuto || f.channels.includes(v);
              return (
                <button key={v} type="button" disabled={!isOwner || isAuto || off} onClick={() => toggle("channels", v)}
                  title={off ? "Switched off in Settings → Notifications" : isAuto ? "Auto-send is on for this channel" : !isOwner ? "Only the Owner chooses channels" : ""}
                  className={cx("rounded-full border px-3 py-1.5 text-sm disabled:cursor-not-allowed", on ? "border-emerald-600 bg-emerald-600 text-white" : "border-slate-300 text-slate-600", off && "opacity-40")}>
                  {on ? "✓ " : ""}{l}{isAuto ? " · auto" : ""}
                </button>
              );
            })}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {isOwner ? "Each channel only reaches the people its privacy rule allows (Settings → Notifications)." : "Only the Owner chooses WhatsApp, SMS or email. Channels marked auto are sent for every notice."}
          </p>
        </div>
        <Alert>{error}</Alert>
      </div>
    </Modal>
  );
}
