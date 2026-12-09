import { useState } from "react";
import { Link } from "react-router-dom";
import { post, qs, rows } from "../../api";
import { Alert, Button, Card, Chip, PageHeader, Pager, Select, Table, date, money, useAction, useApi } from "../../components/ui";

export default function Invoices() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, reload] = useApi(`console/invoices${qs({ status, page })}`, [status, page]);
  const { error, run } = useAction();
  return (
    <>
      <PageHeader title="Invoices" subtitle="Subscription payments from Owners." actions={<Select value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All" options={["DUE", "PAID", "FAILED", "VOID"].map((s) => ({ value: s, label: s }))} />} />
      <Alert>{error}</Alert>
      <Card pad={false}>
        <Table rows={data && rows(data)} columns={[
          { key: "school_name", label: "School", render: (r) => <Link className="text-indigo-700 hover:underline" to={`/console/schools/${r.school}`}>{r.school_name}</Link> },
          { key: "plan_code", label: "Plan" },
          { key: "period", label: "Period", render: (r) => `${date(r.period_start)} – ${date(r.period_end)}` },
          { key: "amount", label: "Amount", render: (r) => money(r.amount, r.currency) },
          { key: "status", label: "Status", render: (r) => <Chip value={r.status} /> },
          { key: "method", label: "Method" },
          { key: "x", label: "", render: (r) => r.status === "DUE" && (
            <div className="flex gap-1">
              <Button size="sm" onClick={() => { const reference = prompt("Payment reference"); if (reference !== null) run(async () => (await post(`console/invoices/${r.id}/mark-paid`, { method: "BANK", reference }), reload())); }}>Mark paid</Button>
              <Button size="sm" variant="ghost" onClick={() => run(async () => (await post(`console/invoices/${r.id}/void`), reload()))}>Void</Button>
            </div>
          ) },
        ]} />
        <Pager data={data} page={page} onPage={setPage} />
      </Card>
    </>
  );
}
