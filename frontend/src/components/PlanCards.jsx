import { useState } from "react";
import { Link } from "react-router-dom";
import { post } from "../api";
import { Alert, Button, Modal, cx, date, money, useAction, useApi } from "./ui";
import { useSession } from "../session";

// Card accent per plan colour (set in the console's plan editor).
const THEME = {
  slate: { ring: "border-slate-300", head: "from-slate-600 to-slate-800", badge: "bg-slate-100 text-slate-700", icon: "●" },
  silver: { ring: "border-slate-300", head: "from-slate-300 via-slate-400 to-slate-500", badge: "bg-slate-100 text-slate-700", icon: "◆" },
  gold: { ring: "border-amber-400", head: "from-amber-300 via-amber-500 to-yellow-600", badge: "bg-amber-100 text-amber-800", icon: "★" },
  diamond: { ring: "border-cyan-400", head: "from-cyan-400 via-sky-500 to-indigo-600", badge: "bg-cyan-100 text-cyan-800", icon: "♦" },
  indigo: { ring: "border-indigo-300", head: "from-indigo-500 to-indigo-700", badge: "bg-indigo-100 text-indigo-800", icon: "●" },
  emerald: { ring: "border-emerald-300", head: "from-emerald-500 to-emerald-700", badge: "bg-emerald-100 text-emerald-800", icon: "●" },
  rose: { ring: "border-rose-300", head: "from-rose-500 to-rose-700", badge: "bg-rose-100 text-rose-800", icon: "●" },
};
export const themeFor = (color) => THEME[color] || THEME.indigo;

function limitText(v, label) {
  if (v === null || v === undefined) return `Unlimited ${label.toLowerCase()}`;
  return `${Number(v).toLocaleString()} ${label.toLowerCase()}`;
}

/** Subscription package cards (Basic, Silver, Gold, Diamond, ... all from the console). */
export default function PlanCards({ compact = false, onPaid }) {
  const { user } = useSession();
  const [data, reload] = useApi("plans");
  const [period, setPeriod] = useState(null);
  const [invoice, setInvoice] = useState(null);
  const [coupon, setCoupon] = useState("");
  const { busy, error, run } = useAction();
  if (!data?.plans) return null;
  const per = period || data.period || "MONTHLY";
  const catalog = data.catalog || [];
  const limits = catalog.filter((f) => f.kind === "limit" && f.status === "live" && f.key !== "storage_gb");
  const features = catalog.filter((f) => f.kind === "feature");
  const isOwner = user?.role === "OWNER";
  const currentIdx = data.plans.findIndex((p) => p.is_current);

  const choose = (plan) =>
    run(async () => {
      const r = await post("billing/checkout", { plan: plan.code, period: per, coupon });
      // Safepay hosted checkout; the plan switches on when Safepay's webhook confirms payment.
      if (r.payment_url) return window.location.assign(r.payment_url);
      setInvoice({ ...r.invoice, payment_error: r.payment_error });
      reload();
    });

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm shadow-sm">
          {["MONTHLY", "YEARLY"].map((p) => (
            <button key={p} onClick={() => setPeriod(p)} className={cx("rounded-md px-3 py-1.5 font-medium", per === p ? "bg-indigo-600 text-white" : "text-slate-600 hover:text-slate-900")}>
              {p === "MONTHLY" ? "Monthly" : "Yearly · save 20%"}
            </button>
          ))}
        </div>
        {isOwner && !compact && <input className="input max-w-48" placeholder="Coupon code" value={coupon} onChange={(e) => setCoupon(e.target.value)} />}
      </div>
      <Alert>{error}</Alert>
      <div className={cx("grid gap-4", data.plans.length >= 4 ? "md:grid-cols-2 xl:grid-cols-4" : "md:grid-cols-3")}>
        {data.plans.map((p, i) => {
          const t = themeFor(p.color);
          const price = per === "YEARLY" ? p.yearly_price : p.monthly_price;
          const action = p.is_current ? "Current plan" : i > currentIdx ? `Upgrade to ${p.name}` : `Switch to ${p.name}`;
          return (
            <div key={p.id} className={cx("relative flex flex-col overflow-hidden rounded-xl border-2 bg-white shadow-sm", p.is_current ? "border-indigo-500 ring-2 ring-indigo-100" : p.is_featured ? t.ring : "border-slate-200")}>
              {p.is_featured && !p.is_current && <div className="absolute right-3 top-3 rounded-full bg-white/90 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-700 shadow">Most popular</div>}
              {p.is_current && <div className="absolute right-3 top-3 rounded-full bg-white px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-indigo-700 shadow">Your plan</div>}
              <div className={cx("bg-gradient-to-br px-5 pb-4 pt-5 text-white", t.head)}>
                <div className="flex items-center gap-2 text-lg font-bold drop-shadow-sm">
                  <span>{t.icon}</span> {p.name}
                </div>
                <div className="mt-0.5 min-h-8 text-xs text-white/90">{p.tagline}</div>
                <div className="mt-3 flex items-baseline gap-1">
                  <span className="text-3xl font-extrabold tabular-nums drop-shadow-sm">{money(price, p.currency)}</span>
                  <span className="text-sm text-white/85">/{per === "YEARLY" ? "year" : "month"}</span>
                </div>
                {per === "YEARLY" && Number(p.yearly_saving) > 0 && <div className="text-xs text-white/90">You save {money(p.yearly_saving, p.currency)} a year</div>}
              </div>
              <div className="flex flex-1 flex-col gap-3 p-5 text-sm">
                <ul className="space-y-1">
                  {limits.map((f) => (
                    <li key={f.key} className="flex items-center gap-2 text-slate-700">
                      <span className="text-indigo-500">▸</span> {limitText(p.features[f.key], f.label)}
                    </li>
                  ))}
                </ul>
                {!compact && (
                  <ul className="space-y-1 border-t border-slate-100 pt-3">
                    {features.map((f) => {
                      const on = !!p.features[f.key];
                      return (
                        <li key={f.key} className={cx("flex items-start gap-2", on ? "text-slate-800" : "text-slate-400 line-through decoration-slate-300")}>
                          <span className={on ? "text-emerald-600" : "text-slate-300"}>{on ? "✓" : "✕"}</span>
                          <span>
                            {f.label}
                            {f.status === "soon" && on && <span className="ml-1 rounded bg-slate-100 px-1 text-[10px] font-medium text-slate-500 no-underline">soon</span>}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
                <div className="mt-auto pt-2">
                  {isOwner ? (
                    <Button className="w-full" variant={p.is_current ? "secondary" : "primary"} disabled={busy || p.is_current} onClick={() => choose(p)}>
                      {action}
                    </Button>
                  ) : (
                    !p.is_current && <p className="text-center text-xs text-slate-500">Ask the Owner to upgrade.</p>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      {compact && isOwner && (
        <p className="mt-3 text-right text-sm">
          <Link to="/owner/billing" className="text-indigo-700 hover:underline">Compare every feature →</Link>
        </p>
      )}
      <Modal open={!!invoice} title={`Invoice for ${invoice?.plan}`} onClose={() => (setInvoice(null), onPaid?.())} footer={<Button onClick={() => (setInvoice(null), onPaid?.())}>Done</Button>}>
        {invoice && <InvoiceInstructions invoice={invoice} />}
      </Modal>
    </div>
  );
}

function InvoiceInstructions({ invoice }) {
  const [billing] = useApi("billing");
  return (
    <div className="space-y-3 text-sm">
      <div className="rounded-lg bg-slate-50 p-4">
        <div className="text-slate-500">Amount due</div>
        <div className="text-2xl font-bold">{money(invoice.amount, invoice.currency)}</div>
        <div className="text-slate-500">
          {invoice.period === "YEARLY" ? "Yearly" : "Monthly"} · {date(invoice.period_start)} – {date(invoice.period_end)} · Invoice #{invoice.id}
        </div>
      </div>
      {invoice.payment_error && <Alert tone="warn">{invoice.payment_error}</Alert>}
      <p>{billing?.payment_instructions}</p>
      <Alert tone="info">Your new plan and its features switch on as soon as the payment is confirmed.</Alert>
    </div>
  );
}
