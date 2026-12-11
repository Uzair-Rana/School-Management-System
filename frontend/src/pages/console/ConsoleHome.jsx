import { Link } from "react-router-dom";
import Icon from "../../components/icons";
import { Card, Chip, PageHeader, Stat, money, useApi } from "../../components/ui";
import { Hero, HeroChip, SectionTitle, firstName, greeting } from "../../components/visuals";
import { useSession } from "../../session";

export default function ConsoleHome() {
  const { user } = useSession();
  const [d] = useApi("console/dashboard");
  if (!d || !d.revenue) return <PageHeader title="Home" subtitle="Loading…" />;
  const maxNew = Math.max(1, ...d.growth.map((g) => Math.max(g.new, g.churned || 0)));
  const totalSchools = Object.values(d.schools_by_status).reduce((a, b) => a + b, 0);
  return (
    <>
      <Hero
        eyebrow={`${greeting()}, ${firstName(user)}!`}
        title="Every school on the platform"
        subtitle="Subscriptions, revenue, trials and the schools that need a hand, all at a glance."
      >
        <HeroChip icon="building" value={totalSchools} label="schools" to="/console/schools" />
        <HeroChip icon="trend" value={money(d.revenue.mrr)} label="MRR" />
        <HeroChip icon="alert" value={d.alerts.length} label="alerts" tone={d.alerts.length ? "warn" : "chalk"} />
      </Hero>

      <div className="mb-5 flex flex-wrap gap-2">
        {Object.entries(d.schools_by_status).map(([s, n]) => (
          <Link key={s} to={`/console/schools?status=${s}`} className="flex items-center gap-2 rounded-full border border-slate-200 bg-white py-1 pl-1.5 pr-3 shadow-sm transition hover:border-indigo-300">
            <Chip value={s} />
            <span className="font-display font-semibold tabular-nums">{n}</span>
          </Link>
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon="trend" accent="indigo" label="MRR" value={money(d.revenue.mrr)} sub={`ARR ${money(d.revenue.arr)}`} />
        <Stat icon="wallet" accent="chalk" label="Collected this month" value={money(d.revenue.this_month)} sub={`${d.revenue.renewals_due_30d} renewals due in 30 days`} />
        <Stat icon="sparkle" accent="pencil" label="Trials running" value={d.trials.running} sub={`${d.trials.ending_7d} ending in 7 days · conversion ${d.trials.conversion_pct ?? "—"}%`} />
        <Stat icon="student" accent="brick" label="Students across schools" value={d.usage.students.toLocaleString()} sub={`${d.usage.teachers} teachers · ${d.usage.parents} parents · ${d.usage.whatsapp_sent} WhatsApp this month`} />
      </div>

      <SectionTitle icon="chart">Growth & alerts</SectionTitle>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="New schools, last 12 months" actions={
          <span className="flex items-center gap-3 text-xs text-slate-500">
            <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-indigo-600" />New</span>
            <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-brick-400" />Churned</span>
          </span>
        }>
          <div className="flex h-48 items-end gap-2 border-b border-slate-200 pb-0">
            {d.growth.map((g) => (
              <div key={g.month} className="group flex h-full flex-1 flex-col items-center justify-end gap-1" title={`${g.month}: ${g.new} new, ${g.churned} churned`}>
                <span className="text-[10px] font-semibold tabular-nums text-slate-600 opacity-0 transition group-hover:opacity-100">{g.new}</span>
                <div className="flex w-full items-end justify-center gap-0.5">
                  <div className="w-full max-w-5 rounded-t-md bg-indigo-600 transition group-hover:bg-indigo-500" style={{ height: `${(g.new / maxNew) * 150}px` }} />
                  {g.churned > 0 && <div className="w-full max-w-2 rounded-t-md bg-brick-400" style={{ height: `${(g.churned / maxNew) * 150}px` }} />}
                </div>
              </div>
            ))}
          </div>
          <div className="mt-1.5 flex gap-2">
            {d.growth.map((g) => <div key={g.month} className="flex-1 text-center text-[10px] text-slate-500">{g.month.slice(5)}</div>)}
          </div>
        </Card>
        <Card title={`Alerts (${d.alerts.length})`} pad={false}>
          {d.alerts.length === 0 && (
            <div className="flex flex-col items-center gap-2 py-10 text-sm text-slate-500">
              <span className="grid h-12 w-12 place-items-center rounded-full bg-chalk-50 text-chalk-500"><Icon name="check" /></span>
              Nothing needs attention.
            </div>
          )}
          <ul className="divide-y divide-slate-100 text-sm">
            {d.alerts.slice(0, 12).map((a, i) => (
              <li key={i} className="flex items-center gap-3 px-4 py-2.5">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-pencil-50 text-pencil-600"><Icon name="alert" className="h-4 w-4" /></span>
                <Link to={`/console/schools/${a.school}`} className="min-w-0 flex-1 truncate font-semibold text-indigo-700 hover:underline">{a.name}</Link>
                <span className="text-right text-xs text-slate-500">{a.detail}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
