import { useEffect, useState } from "react";
import { patch, post, qs, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, PageHeader, Pager, Select, Stat, Table, Tabs, date, money, thisMonth, useAction, useApi } from "../../components/ui";
import { useFeature, useLive, useSession } from "../../session";
import { Locked } from "../../components/ui";
import { downloadCsv } from "./Students";

export default function Fees() {
  const { user } = useSession();
  const isAdmin = user.role === "ADMIN";
  const [tab, setTab] = useState("vouchers");
  const [month, setMonth] = useState(thisMonth());
  const live = useLive("fees");
  const [sum, reloadSum] = useApi(`fees/vouchers/summary${qs({ month })}`, [month, live]);
  return (
    <>
      <PageHeader title="Fees" subtitle="School fees go straight to the school's own merchant account." actions={<Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />} />
      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        <Stat label="Billed" value={money(sum?.billed)} sub={`${sum?.vouchers ?? 0} vouchers`} />
        <Stat label="Collected" value={money(sum?.collected)} />
        <Stat label="Pending" value={money(sum?.pending)} sub={`${sum?.defaulters ?? 0} overdue`} tone={sum?.defaulters ? "bad" : undefined} />
        <Stat label="Receipts to verify" value={sum?.awaiting_verification ?? 0} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "vouchers", label: "Vouchers" }, { value: "verify", label: "Verify receipts" }, { value: "calls", label: "Call list" }, ...(isAdmin ? [{ value: "setup", label: "Fee setup" }] : [])]} />
      {tab === "vouchers" && <Vouchers month={month} isAdmin={isAdmin} onChange={reloadSum} />}
      {tab === "verify" && <Verify isAdmin={isAdmin} onChange={reloadSum} />}
      {tab === "calls" && <Vouchers month="" callList isAdmin={isAdmin} onChange={reloadSum} />}
      {tab === "setup" && <Setup />}
    </>
  );
}

function Vouchers({ month, isAdmin, onChange, callList }) {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [month, status]);
  const [data, reload] = useApi(`fees/vouchers${qs({ month, status, call_list: callList ? 1 : "", page })}`, [month, status, page]);
  const canExport = useFeature("data_export");
  const [collect, setCollect] = useState(null);
  const { busy, error, run } = useAction();
  const done = () => { reload(); onChange(); };
  return (
    <>
      {isAdmin && !callList && (
        <div className="mb-3 flex gap-2">
          <Button onClick={() => run(async () => { const r = await post("fees/vouchers/generate", { month }); alert(`${r.created} vouchers created${r.skipped_no_fee_structure ? `, ${r.skipped_no_fee_structure} students skipped (no fee set for their class)` : ""}.`); done(); })}>Generate vouchers for {month}</Button>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["UNPAID", "PARTIAL", "PAID"].map((s) => ({ value: s, label: s.toLowerCase() }))} className="w-40" />
          <div className="ml-auto">{canExport ? <Button variant="secondary" onClick={() => downloadCsv(`fees/vouchers${qs({ month, status, export: "csv" })}`, `fee-vouchers-${month}.csv`)}>Export</Button> : <Locked feature="data_export" inline>Export</Locked>}</div>
        </div>
      )}
      {callList && <p className="mb-2 text-sm text-slate-500">Vouchers 15+ days overdue (step 4 of the reminder ladder): call these parents.</p>}
      <Alert>{error}</Alert>
      <Card pad={false}>
        <Table rows={data && rows(data)} columns={[
          { key: "student", label: "Student", render: (v) => <div><div className="font-medium">{v.student}</div><div className="text-xs text-slate-500">{v.admission_no} · {v.section}</div></div> },
          { key: "month", label: "Month", render: (v) => v.month.slice(0, 7) },
          { key: "total", label: "Total", render: (v) => <div>{money(v.total)}{Number(v.discount) > 0 && <div className="text-xs text-slate-500">−{money(v.discount)} concession</div>}{Number(v.late_fee) > 0 && <div className="text-xs text-rose-600">+{money(v.late_fee)} late</div>}</div> },
          { key: "paid", label: "Paid", render: (v) => money(v.paid) },
          { key: "balance", label: "Balance", render: (v) => money(v.balance) },
          { key: "due_date", label: "Due", render: (v) => date(v.due_date) },
          { key: "status", label: "Status", render: (v) => <Chip value={v.status} /> },
          { key: "x", label: "", render: (v) => isAdmin && v.status !== "PAID" && <Button size="sm" onClick={() => setCollect({ v, amount: v.balance, method: "CASH", gateway_ref: "" })}>Collect</Button> },
        ]} />
        <Pager data={data} page={page} onPage={setPage} />
      </Card>
      <Modal open={!!collect} title={`Collect fee: ${collect?.v.student}`} onClose={() => setCollect(null)} footer={<Button disabled={busy} onClick={() => run(async () => { await post(`fees/vouchers/${collect.v.id}/collect`, { amount: collect.amount, method: collect.method, gateway_ref: collect.gateway_ref }); setCollect(null); done(); })}>Record and send receipt</Button>}>
        {collect && (
          <div className="space-y-3">
            <Field label={`Amount (balance ${money(collect.v.balance)})`}><Input type="number" value={collect.amount} onChange={(e) => setCollect({ ...collect, amount: e.target.value })} /></Field>
            <Field label="Method"><Select value={collect.method} onChange={(e) => setCollect({ ...collect, method: e.target.value })} options={["CASH", "BANK", "RAAST", "JAZZCASH", "EASYPAISA", "CARD"].map((m) => ({ value: m, label: m }))} /></Field>
            {collect.method !== "CASH" && <Field label="Reference"><Input value={collect.gateway_ref} onChange={(e) => setCollect({ ...collect, gateway_ref: e.target.value })} /></Field>}
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>
    </>
  );
}

function Verify({ isAdmin, onChange }) {
  const [data, reload] = useApi("fees/payments?pending=1&page_size=500");
  const { error, run } = useAction();
  const { session } = useSession();
  const openFile = async (url) => {
    const path = url.replace(/^.*\/media\//, "");
    const res = await fetch(`/api/files/${path}`, { headers: { Authorization: `Bearer ${session.access}`, "X-School": session.school.schema } });
    window.open(URL.createObjectURL(await res.blob()));
  };
  return (
    <>
      <Alert>{error}</Alert>
      <Card pad={false}>
        <Table rows={data && rows(data)} empty="No receipts waiting." columns={[
          { key: "student", label: "Student" },
          { key: "month", label: "Month", render: (p) => p.month?.slice(0, 7) },
          { key: "amount", label: "Amount", render: (p) => money(p.amount) },
          { key: "method", label: "Method" },
          { key: "gateway_ref", label: "Reference" },
          { key: "receipt_image", label: "Receipt", render: (p) => p.receipt_image ? <button className="text-indigo-700 hover:underline" onClick={() => openFile(p.receipt_image)}>View</button> : "—" },
          { key: "submitted_by_name", label: "From" },
          { key: "x", label: "", render: (p) => isAdmin && (
            <div className="flex gap-1">
              <Button size="sm" onClick={() => run(async () => (await post(`fees/payments/${p.id}/verify`), reload(), onChange()))}>Verify</Button>
              <Button size="sm" variant="ghost" onClick={() => run(async () => (await post(`fees/payments/${p.id}/reject`), reload(), onChange()))}>Reject</Button>
            </div>
          ) },
        ]} />
      </Card>
    </>
  );
}

function Setup() {
  const [structures, reload] = useApi("fees/structures");
  const [classes] = useApi("classes");
  const [sessions] = useApi("sessions");
  const [settings] = useApi("fees/settings");
  const [cfg, setCfg] = useState(null);
  const remindersOn = useFeature("fee_reminders");
  const [f, setF] = useState({ class_level: "", monthly_fee: "", due_day: 10 });
  const { error, run } = useAction();
  useEffect(() => { if (settings && !Array.isArray(settings)) setCfg(settings); }, [settings]);
  const current = sessions && rows(sessions).find((s) => s.is_current);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title={`Monthly fee per class (${current?.name || "no current session"})`}>
        <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("fees/structures", { ...f, session: current?.id }), setF({ class_level: "", monthly_fee: "", due_day: 10 }), reload())); }}>
          <Select value={f.class_level} onChange={(e) => setF({ ...f, class_level: e.target.value })} placeholder="Class" options={classes ? rows(classes).map((c) => ({ value: c.id, label: c.name })) : []} />
          <Input type="number" placeholder="Monthly fee" value={f.monthly_fee} onChange={(e) => setF({ ...f, monthly_fee: e.target.value })} />
          <Input type="number" className="w-24" title="Due day of month" value={f.due_day} onChange={(e) => setF({ ...f, due_day: e.target.value })} />
          <Button>Add</Button>
        </form>
        <Alert>{error}</Alert>
        <Table rows={structures && rows(structures)} columns={[{ key: "class_name", label: "Class" }, { key: "monthly_fee", label: "Monthly fee", render: (s) => money(s.monthly_fee) }, { key: "due_day", label: "Due day" }]} />
      </Card>
      <Card title="Reminder ladder, late fee & payment accounts">
        {!remindersOn && <div className="mb-3"><Locked feature="fee_reminders">Your plan does not send automatic reminders or add late fees. You can still collect fees and follow up yourself.</Locked></div>}
        <p className="mb-3 text-xs text-slate-500">Shared with the Owner. <a href="/admin/settings?tab=fees" className="text-indigo-700 hover:underline">Change in Settings → Fees & payments</a></p>
        {cfg && (
          <form className="grid grid-cols-2 gap-3" onSubmit={(e) => e.preventDefault()}>
            {[["remind_days_before", "Reminder: days before due"], ["overdue_notice_day", "Overdue notice: day +"], ["late_fee_day", "Late fee added: day +"], ["late_fee_amount", "Late fee amount"], ["call_list_day", "Call list: day +"], ["merchant_raast_iban", "Raast IBAN"], ["merchant_jazzcash_id", "JazzCash account"], ["merchant_easypaisa_id", "Easypaisa account"]].map(([k, l]) => (
              <Field key={k} label={l}><Input value={cfg[k] ?? ""} disabled readOnly /></Field>
            ))}
          </form>
        )}
      </Card>
    </div>
  );
}
