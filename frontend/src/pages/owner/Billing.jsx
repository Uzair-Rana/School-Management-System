import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import PlanCards from "../../components/PlanCards";
import { Alert, Bar, Card, Chip, PageHeader, Table, date, money, useApi } from "../../components/ui";
import { useSession } from "../../session";

export default function Billing() {
  const [d, reload] = useApi("billing");
  const { reloadSchool } = useSession();
  const [params] = useSearchParams();
  const returned = params.get("payment"); // set by Safepay's redirect back here
  useEffect(() => {
    if (returned !== "done") return undefined;
    // The webhook usually lands within seconds of the redirect; refresh a few times.
    const t = [3000, 8000, 20000].map((ms) => setTimeout(() => (reload(), reloadSchool()), ms));
    return () => t.forEach(clearTimeout);
  }, [returned]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d?.subscription) return <PageHeader title="Subscription & billing" subtitle="Loading…" />;
  const s = d.subscription;
  return (
    <>
      <PageHeader title="Subscription & billing" subtitle="Only the Owner pays. Every login in your agency rides on this subscription." />
      {returned === "done" && (
        <div className="mb-4"><Alert tone="ok">Payment received by Safepay. Your plan switches on as soon as Safepay confirms it, usually within a minute.</Alert></div>
      )}
      {returned === "cancelled" && (
        <div className="mb-4"><Alert tone="warn">Payment was cancelled. Your invoice is still open; choose a package to try again.</Alert></div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Current plan">
          <div className="space-y-1.5 text-sm">
            <div className="flex justify-between"><span>Plan</span><b>{s.plan_name}</b></div>
            <div className="flex justify-between"><span>Status</span><Chip value={s.status} /></div>
            <div className="flex justify-between"><span>Billing</span><span>{s.period?.toLowerCase() || "—"}</span></div>
            {s.status === "TRIAL" && <div className="flex justify-between"><span>Trial ends</span><span>{date(s.trial_ends_on)}</span></div>}
            <div className="flex justify-between"><span>Paid until</span><span>{date(s.current_period_end)}</span></div>
            <div className="flex justify-between"><span>Next payment</span><b>{money(s.next_price, s.currency)}</b></div>
          </div>
        </Card>
        <Card title="Usage">
          <div className="space-y-3">
            {Object.entries(d.limits).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-2 text-sm">
                <span>{d.catalog?.find((c) => c.key === k)?.label || k}</span>
                <Bar used={v.used} limit={v.limit} />
              </div>
            ))}
          </div>
        </Card>
      </div>

      <section className="mt-6">
        <h2 className="mb-3 text-lg font-semibold">Choose a package</h2>
        <PlanCards onPaid={() => (reload(), reloadSchool())} />
      </section>

      <Card title="Invoices" className="mt-6" pad={false}>
        <Table rows={d.invoices} columns={[
          { key: "period_start", label: "Period", render: (r) => `${date(r.period_start)} – ${date(r.period_end)}` },
          { key: "amount", label: "Amount", render: (r) => money(r.amount, r.currency) },
          { key: "status", label: "Status", render: (r) => <Chip value={r.status} /> },
          { key: "method", label: "Method" },
          { key: "paid_at", label: "Paid", render: (r) => date(r.paid_at) },
        ]} />
      </Card>
    </>
  );
}
