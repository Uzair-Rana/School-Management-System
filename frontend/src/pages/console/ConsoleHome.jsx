import { Link } from "react-router-dom";
import { Card, Chip, PageHeader, Stat, money, useApi } from "../../components/ui";

export default function ConsoleHome() {
  const [d] = useApi("console/dashboard");
  if (!d || !d.revenue) return <PageHeader title="Home" subtitle="Loading…" />;
  const maxNew = Math.max(1, ...d.growth.map((g) => g.new));
  return (
    <>
      <PageHeader title="Home" subtitle="Every agency on the platform at a glance." />
      <div className="mb-4 flex flex-wrap gap-2">
        {Object.entries(d.schools_by_status).map(([s, n]) => (
          <Link key={s} to={`/console/schools?status=${s}`} className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 shadow-sm hover:border-indigo-300">
            <Chip value={s} />
            <span className="font-semibold tabular-nums">{n}</span>
          </Link>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="MRR" value={money(d.revenue.mrr)} sub={`ARR ${money(d.revenue.arr)}`} />
        <Stat label="Collected this month" value={money(d.revenue.this_month)} sub={`${d.revenue.renewals_due_30d} renewals due in 30 days`} />
        <Stat label="Trials running" value={d.trials.running} sub={`${d.trials.ending_7d} ending in 7 days · conversion ${d.trials.conversion_pct ?? "—"}%`} />
        <Stat label="Students across agencies" value={d.usage.students.toLocaleString()} sub={`${d.usage.teachers} teachers · ${d.usage.parents} parents · ${d.usage.whatsapp_sent} WhatsApp this month`} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Growth (12 months)">
          <div className="flex h-40 items-end gap-1.5">
            {d.growth.map((g) => (
              <div key={g.month} className="flex flex-1 flex-col items-center gap-1" title={`${g.month}: ${g.new} new, ${g.churned} churned`}>
                <div className="w-full rounded-t bg-indigo-500" style={{ height: `${(g.new / maxNew) * 120}px` }} />
                <div className="text-[10px] text-slate-500">{g.month.slice(5)}</div>
              </div>
            ))}
          </div>
        </Card>
        <Card title={`Alerts (${d.alerts.length})`}>
          {d.alerts.length === 0 && <p className="text-sm text-slate-500">Nothing needs attention.</p>}
          <ul className="divide-y divide-slate-100 text-sm">
            {d.alerts.slice(0, 12).map((a, i) => (
              <li key={i} className="flex justify-between gap-2 py-2">
                <Link to={`/console/schools/${a.school}`} className="font-medium text-indigo-700 hover:underline">
                  {a.name}
                </Link>
                <span className="text-slate-500">{a.detail}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
