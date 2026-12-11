import { useEffect, useState } from "react";
import { api, rows } from "../../api";
import { Alert, Button, Card, Chip, Field, Input, Modal, Select, Stat, Table, cx, date, money, useAction, useApi } from "../../components/ui";
import TodayTimetable from "../../components/TodayTimetable";
import { useAttendance, useFeature, useLive, useSession } from "../../session";
import { Hero, HeroChip, firstName, greeting } from "../../components/visuals";

/** Parent (with sibling switcher) and Student home: attendance, fees and payment, notices. */
export default function Family() {
  const { user } = useSession();
  const [me] = useApi("me");
  const [students] = useApi(user.role === "STUDENT" ? "students" : null);
  const children = user.role === "PARENT" ? me?.children || [] : (students ? rows(students) : []).map((s) => ({ id: s.id, full_name: s.full_name }));
  const [childId, setChildId] = useState("");
  useEffect(() => { if (!childId && children[0]) setChildId(children[0].id); }, [children, childId]);
  const child = children.find((c) => c.id === childId);

  return (
    <>
      <Hero
        eyebrow={`${greeting()}, ${firstName(user)}!`}
        title={child ? child.full_name : user.role === "PARENT" ? "My children" : "My school"}
        subtitle={<SchoolHours />}
      >
        {children.length > 1 && children.map((c) => (
          <button key={c.id} onClick={() => setChildId(c.id)} className={cx("rounded-full px-3.5 py-1.5 text-sm font-semibold ring-1 transition", c.id === childId ? "bg-pencil-300 text-chalk-900 ring-pencil-300" : "bg-white/10 text-white ring-white/20 hover:bg-white/20")}>{c.full_name}</button>
        ))}
        {children.length <= 1 && <HeroChip icon="calendar" value={new Date().toLocaleDateString(undefined, { day: "numeric", month: "short" })} label="today" />}
      </Hero>
      <TodayTimetable />
      {me && children.length === 0 && <Card>No students are linked to your account yet.</Card>}
      {childId && <ChildView id={childId} />}
    </>
  );
}

function SchoolHours() {
  const att = useAttendance();
  if (!att.school_starts_at) return null;
  return <>School hours {String(att.school_starts_at).slice(0, 5)}–{String(att.school_ends_at || "").slice(0, 5)} · attendance {att.method === "BIOMETRIC" ? "by biometric device" : att.method === "HYBRID" ? "by device and teachers" : "marked by teachers"}</>;
}

function ChildView({ id }) {
  const canPay = useFeature("online_fees");
  const live = useLive("attendance", "fees");
  const [att] = useApi(`attendance/student/${id}`, [id, live]);
  const [vouchers, reload] = useApi(`fees/vouchers?student=${id}&page_size=100`, [id, live]);
  const [pay, setPay] = useState(null);
  const s = att?.summary || {};
  const list = vouchers ? rows(vouchers) : [];
  const due = list.reduce((a, v) => a + Number(v.balance), 0);
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat icon="check" accent="chalk" label="Attendance this session" value={s.percent != null ? `${s.percent}%` : "—"} sub={`${s.ABSENT || 0} absent · ${s.LATE || 0} late · ${s.LEAVE || 0} leave`} tone={s.percent != null && s.percent < 75 ? "bad" : undefined} />
        <Stat icon="coins" accent="pencil" label="Fees due" value={money(due)} tone={due > 0 ? "bad" : undefined} />
        <Stat icon="calendar" accent="indigo" label="Days recorded" value={s.total || 0} />
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card title="Fees" pad={false}>
          <Table rows={vouchers && list} columns={[
            { key: "month", label: "Month", render: (v) => v.month.slice(0, 7) },
            { key: "total", label: "Amount", render: (v) => money(v.total) },
            { key: "balance", label: "Balance", render: (v) => money(v.balance) },
            { key: "due_date", label: "Due", render: (v) => date(v.due_date) },
            { key: "status", label: "Status", render: (v) => <div><Chip value={v.status} />{v.payments.some((p) => !p.verified && !p.rejected) && <div className="text-xs text-amber-700">receipt being checked</div>}</div> },
            { key: "x", label: "", render: (v) => v.status !== "PAID" && (canPay ? <Button size="sm" onClick={() => setPay(v)}>Pay</Button> : <span className="text-xs text-slate-500">Pay at the school counter</span>) },
          ]} />
        </Card>
        <Card title="Recent attendance" pad={false}>
          <Table rows={att?.days?.slice(0, 30)} columns={[
            { key: "date", label: "Day", render: (d) => date(d.date) },
            { key: "status", label: "Status", render: (d) => <Chip value={d.status} /> },
            { key: "check_in", label: "Arrived", render: (d) => (d.check_in ? `🖐 ${String(d.check_in).slice(0, 5)}` : "") },
            { key: "parent_reply", label: "Your reason" },
          ]} />
        </Card>
      </div>
      <PayModal voucher={pay} onClose={() => setPay(null)} onDone={() => { setPay(null); reload(); }} />
    </>
  );
}

function PayModal({ voucher, onClose, onDone }) {
  const [cfg] = useApi(voucher ? "fees/settings" : null, [voucher?.id]);
  const [f, setF] = useState({ amount: "", method: "RAAST", gateway_ref: "" });
  const [file, setFile] = useState(null);
  const { busy, error, run } = useAction();
  useEffect(() => { if (voucher) setF({ amount: voucher.balance, method: "RAAST", gateway_ref: "" }); }, [voucher]);
  if (!voucher) return null;
  return (
    <Modal open title={`Pay fee · ${voucher.month.slice(0, 7)}`} onClose={onClose} footer={<Button disabled={busy} onClick={() => run(async () => {
      const form = new FormData();
      Object.entries(f).forEach(([k, v]) => form.append(k, v));
      if (file) form.append("receipt_image", file);
      await api(`fees/vouchers/${voucher.id}/submit-receipt`, { method: "POST", form });
      onDone();
    })}>Submit payment</Button>}>
      <div className="space-y-3">
        {cfg && !Array.isArray(cfg) && (
          <Alert tone="info">
            Pay the school directly, then send the transaction ID or a photo of the receipt.
            {cfg.merchant_raast_iban && <div>Raast / IBAN: <b>{cfg.merchant_raast_iban}</b></div>}
            {cfg.merchant_jazzcash_id && <div>JazzCash: <b>{cfg.merchant_jazzcash_id}</b></div>}
            {cfg.merchant_easypaisa_id && <div>Easypaisa: <b>{cfg.merchant_easypaisa_id}</b></div>}
          </Alert>
        )}
        <Field label={`Amount (balance ${money(voucher.balance)})`}><Input type="number" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label="Paid by"><Select value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })} options={["RAAST", "JAZZCASH", "EASYPAISA", "BANK"].map((m) => ({ value: m, label: m }))} /></Field>
        <Field label="Transaction ID"><Input value={f.gateway_ref} onChange={(e) => setF({ ...f, gateway_ref: e.target.value })} /></Field>
        <Field label="Receipt photo (optional)"><input type="file" accept="image/*,.pdf" onChange={(e) => setFile(e.target.files[0])} /></Field>
        <Alert>{error}</Alert>
      </div>
    </Modal>
  );
}
