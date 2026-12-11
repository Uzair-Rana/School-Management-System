import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useSession as useSessionSafe } from "../session";
import Icon from "./icons";

export function cx(...c) {
  return c.filter(Boolean).join(" ");
}

export function Button({ variant = "primary", size = "md", className, ...p }) {
  const v = {
    primary: "bg-indigo-600 text-white shadow-sm shadow-indigo-900/20 hover:bg-indigo-700 disabled:bg-indigo-300 disabled:shadow-none",
    secondary: "bg-white text-slate-700 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400",
    danger: "bg-rose-600 text-white hover:bg-rose-700 disabled:bg-rose-300",
    ghost: "text-slate-600 hover:bg-slate-100",
  }[variant];
  const s = { sm: "px-2.5 py-1 text-xs", md: "px-3.5 py-2 text-sm" }[size];
  return <button className={cx("inline-flex items-center justify-center gap-1.5 rounded-lg font-semibold transition disabled:cursor-not-allowed", v, s, className)} {...p} />;
}

export function Field({ label, hint, error, children, className }) {
  return (
    <label className={cx("block", className)}>
      {label && <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>}
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-rose-600">{error}</span>}
    </label>
  );
}

export const Input = (p) => <input {...p} className={cx("input", p.className)} />;
export const Textarea = (p) => <textarea rows={4} {...p} className={cx("input", p.className)} />;
export function Select({ options = [], placeholder, ...p }) {
  return (
    <select {...p} className={cx("input", p.className)}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

export function Card({ title, actions, children, className, pad = true }) {
  return (
    <section className={cx("rounded-xl border border-slate-200 bg-white shadow-[0_1px_2px_rgba(31,28,23,0.04),0_4px_14px_-6px_rgba(31,28,23,0.08)]", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <h2 className="font-display text-[15px] font-semibold text-slate-900">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

const STAT_ACCENT = {
  indigo: ["bg-indigo-50 text-indigo-700", "bg-indigo-600"],
  chalk: ["bg-chalk-50 text-chalk-600", "bg-chalk-500"],
  pencil: ["bg-pencil-50 text-pencil-600", "bg-pencil-400"],
  brick: ["bg-brick-50 text-brick-600", "bg-brick-500"],
};

/** Report-card style figure: icon sticker, serif number, coloured tab on top. */
export function Stat({ label, value, sub, tone, icon, accent }) {
  const a = STAT_ACCENT[tone === "bad" ? "brick" : accent || "indigo"];
  return (
    <div className="rise relative overflow-hidden rounded-xl border border-slate-200 bg-white p-4 shadow-[0_1px_2px_rgba(31,28,23,0.04),0_4px_14px_-6px_rgba(31,28,23,0.08)]">
      <span className={cx("absolute left-4 top-0 h-1 w-10 rounded-b", a[1])} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">{label}</div>
          <div className={cx("mt-1.5 truncate font-display text-[28px] font-semibold leading-none tabular-nums", tone === "bad" ? "text-brick-600" : "text-slate-900")}>{value}</div>
        </div>
        {icon && <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-xl", a[0])}><Icon name={icon} /></span>}
      </div>
      {sub && <div className="mt-2 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="font-display text-2xl font-semibold text-slate-900"><span className="highlight">{title}</span></h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{actions}</div>
    </div>
  );
}

const CHIP = {
  TRIAL: "bg-blue-100 text-blue-800",
  ACTIVE: "bg-emerald-100 text-emerald-800",
  GRACE: "bg-amber-100 text-amber-800",
  READ_ONLY: "bg-orange-100 text-orange-800",
  SUSPENDED: "bg-rose-100 text-rose-800",
  CANCELLED: "bg-slate-200 text-slate-700",
  INVITED: "bg-slate-200 text-slate-700",
  DISABLED: "bg-slate-200 text-slate-600",
  PAID: "bg-emerald-100 text-emerald-800",
  PARTIAL: "bg-amber-100 text-amber-800",
  UNPAID: "bg-rose-100 text-rose-800",
  DUE: "bg-amber-100 text-amber-800",
  FAILED: "bg-rose-100 text-rose-800",
  VOID: "bg-slate-200 text-slate-600",
  PRESENT: "bg-emerald-100 text-emerald-800",
  LATE: "bg-amber-100 text-amber-800",
  HALF_DAY: "bg-yellow-100 text-yellow-800",
  ABSENT: "bg-rose-100 text-rose-800",
  LEAVE: "bg-sky-100 text-sky-800",
  PENDING: "bg-amber-100 text-amber-800",
  APPROVED: "bg-emerald-100 text-emerald-800",
  REJECTED: "bg-rose-100 text-rose-800",
};

export function Chip({ value, children }) {
  return (
    <span className={cx("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium", CHIP[value] || "bg-slate-100 text-slate-700")}>
      {children || String(value || "—").replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase())}
    </span>
  );
}

export function Table({ columns, rows, empty = "Nothing here yet.", onRow, rowKey = (r) => r.id }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/70 text-left text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">
            {columns.map((c) => (
              <th key={c.key || c.label} className={cx("whitespace-nowrap px-3 py-2", c.className)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows?.length ? (
            rows.map((r) => (
              <tr key={rowKey(r)} onClick={onRow ? () => onRow(r) : undefined} className={cx("border-b border-slate-100 last:border-0", onRow && "cursor-pointer hover:bg-pencil-50/60")}>
                {columns.map((c) => (
                  <td key={c.key || c.label} className={cx("px-3 py-2 align-middle", c.className)}>
                    {c.render ? c.render(r) : r[c.key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))
          ) : (
            <tr>
              <td colSpan={columns.length} className="px-3 py-10 text-center text-slate-500">
                {rows ? empty : "Loading…"}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export function Modal({ open, title, onClose, children, footer, wide }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-16" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={cx("w-full overflow-hidden rounded-xl bg-white shadow-2xl", wide ? "max-w-3xl" : "max-w-lg")} role="dialog" aria-modal="true">
        <header className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <h3 className="font-display text-lg font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
            ✕
          </button>
        </header>
        <div className="max-h-[70vh] overflow-y-auto p-5">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-slate-100 px-5 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

export function Alert({ tone = "error", children }) {
  if (!children) return null;
  const t = { error: "border-rose-200 bg-rose-50 text-rose-800", info: "border-sky-200 bg-sky-50 text-sky-800", ok: "border-emerald-200 bg-emerald-50 text-emerald-800", warn: "border-amber-200 bg-amber-50 text-amber-900" }[tone];
  return <div className={cx("rounded-md border px-3 py-2 text-sm", t)}>{children}</div>;
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((t) => (
        <button key={t.value} onClick={() => onChange(t.value)} className={cx("whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", value === t.value ? "border-pencil-400 text-indigo-800" : "border-transparent text-slate-500 hover:text-slate-800")}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Bar({ used, limit }) {
  if (limit == null) return <span className="text-xs text-slate-500">{used ?? 0} / unlimited</span>;
  const pct = Math.min(100, Math.round(((used || 0) / Math.max(1, limit)) * 100));
  return (
    <div className="min-w-28">
      <div className="text-xs tabular-nums text-slate-600">
        {(used ?? 0).toLocaleString()} / {Number(limit).toLocaleString()}
      </div>
      <div className="mt-1 h-1.5 rounded bg-slate-100">
        <div className={cx("h-1.5 rounded", pct >= 90 ? "bg-rose-500" : pct >= 75 ? "bg-amber-500" : "bg-indigo-500")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

/** Load data from the API; returns [data, reload, error]. */
export function useApi(path, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    if (!path) return;
    setError("");
    try {
      setData(await api(path));
    } catch (e) {
      setError(e.message);
      setData((d) => d ?? []);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => {
    load();
  }, [load]);
  return [data, load, error];
}

/** Wrap an async action with busy and error state. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn) => {
    setBusy(true);
    setError("");
    try {
      return await fn();
    } catch (e) {
      setError(e.data ? errorText(e.data) : e.message);
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

export const money = (v, cur = "Rs") => (v == null ? "—" : `${cur} ${Number(v).toLocaleString(undefined, { maximumFractionDigits: 0 })}`);
export const date = (v) => (v ? new Date(v).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
export const dateTime = (v) => (v ? new Date(v).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
export const bytes = (n) => {
  if (!n) return "0 MB";
  const gb = n / 1024 ** 3;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${(n / 1024 ** 2).toFixed(0)} MB`;
};
export const today = () => new Date().toLocaleDateString("en-CA"); // local YYYY-MM-DD
export const thisMonth = () => today().slice(0, 7);


/** Page control for DRF paginated lists ({count, next, previous, results}). */
export function Pager({ data, page, onPage, size = 50 }) {
  if (!data || Array.isArray(data) || !data.count || data.count <= size) return null;
  const pages = Math.ceil(data.count / size);
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2 text-sm text-slate-600">
      <span>
        {(page - 1) * size + 1}–{Math.min(page * size, data.count)} of {data.count.toLocaleString()}
      </span>
      <div className="flex gap-1">
        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <span className="px-2 py-1 text-xs">Page {page} of {pages}</span>
        <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  );
}

/** Shown in place of a feature the agency's plan does not include. */
export function Locked({ feature, title, children, inline }) {
  const { school, user } = useSessionSafe();
  const info = school?.catalog?.find((f) => f.key === feature);
  const label = title || info?.label || "This feature";
  if (inline)
    return (
      <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-xs font-medium text-amber-800" title={`${label} is not in your plan`}>
        🔒 {children || "Upgrade"}
      </span>
    );
  return (
    <div className="rounded-xl border border-dashed border-amber-300 bg-amber-50/60 p-6 text-center">
      <div className="text-2xl">🔒</div>
      <h3 className="mt-1 font-semibold text-slate-900">{label}</h3>
      <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">{children || `${label} is not included in your current plan (${school?.plan || "—"}).`}</p>
      {user?.role === "OWNER" ? (
        <a href="/owner/billing" className="mt-3 inline-block rounded-md bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-700">See plans and upgrade</a>
      ) : (
        <p className="mt-3 text-xs text-slate-500">Ask the Owner to upgrade the plan.</p>
      )}
    </div>
  );
}

/** Like useApi, but stays live: re-reads every `ms` and when the window regains focus.
 *  Used by shared settings so the Owner's and Admin's pages show each other's changes in seconds. */
export function useLiveApi(path, ms = 5000) {
  const [data, setData] = useState(null);
  const load = useCallback(async () => {
    if (!path) return;
    try {
      setData(await api(path));
    } catch {
      /* keep the last good copy; the next tick retries */
    }
  }, [path]);
  useEffect(() => {
    load();
    if (!path) return undefined;
    const id = setInterval(load, ms);
    window.addEventListener("focus", load);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", load);
    };
  }, [load, ms, path]);
  return [data, load];
}

/** "Changed by Bilal Ahmed (admin) · 28 Nov, 10:17" */
export function ChangedBy({ who, at }) {
  if (!who && !at) return null;
  return <span className="text-xs text-slate-400">Last changed{who ? ` by ${who}` : ""}{at ? ` · ${dateTime(at)}` : ""}</span>;
}
