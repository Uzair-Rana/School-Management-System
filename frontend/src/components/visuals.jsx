import { Link } from "react-router-dom";
import Icon from "./icons";
import { cx } from "./ui";

export function greeting(d = new Date()) {
  const h = d.getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
export const firstName = (u) => (u?.full_name || u?.email || "").split(/[\s@]/)[0];
export const longDate = (d = new Date()) => d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

/** School crest: a shield with the school's initials, laurel and ribbon. */
export function Crest({ name = "", className = "h-11 w-11" }) {
  const initials = name.split(/\s+/).filter((w) => /^[A-Za-z]/.test(w)).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "S";
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden="true">
      <path d="M24 3 7 9v12c0 11 7.3 19.6 17 23 9.7-3.4 17-12 17-23V9z" fill="#f2b322" />
      <path d="M24 6.5 10 11.5v9.7c0 9.2 6 16.5 14 19.6 8-3.1 14-10.4 14-19.6v-9.7z" fill="#1f3466" />
      <path d="M24 6.5v34.3c8-3.1 14-10.4 14-19.6v-9.7z" fill="#243d7d" />
      <path d="M13 33c2 2.5 4.5 4.3 7 5.4M35 33c-2 2.5-4.5 4.3-7 5.4" stroke="#f2b322" strokeWidth="1.3" fill="none" strokeLinecap="round" />
      <text x="24" y="27" textAnchor="middle" fontFamily="Fraunces, Georgia, serif" fontWeight="700" fontSize={initials.length > 1 ? 13 : 16} fill="#fff8e6">{initials}</text>
      <path d="M17 13.5h14" stroke="#f2b322" strokeWidth="1.2" strokeLinecap="round" />
    </svg>
  );
}

/** Chalk doodles drawn over a chalkboard surface. */
export function ChalkDoodles({ className }) {
  return (
    <svg className={cx("pointer-events-none absolute inset-0 h-full w-full", className)} preserveAspectRatio="xMidYMid slice" viewBox="0 0 800 220" aria-hidden="true">
      <g fill="none" stroke="#fff" strokeOpacity=".13" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M30 190 l14-28 14 28 M36 178h16" />
        <path d="M300 30l6 12 13 2-9 9 2 13-12-6-12 6 2-13-9-9 13-2z" />
        <path d="M560 180c20-30 60-30 80 0" />
        <path d="M600 40l40 14-40 14 8-14z M608 54h32" />
        <circle cx="470" cy="190" r="12" /><ellipse cx="470" cy="190" rx="26" ry="8" /><ellipse cx="470" cy="190" rx="26" ry="8" transform="rotate(60 470 190)" /><ellipse cx="470" cy="190" rx="26" ry="8" transform="rotate(-60 470 190)" />
        <path d="M720 150h60v14h-60z M730 150v6 M740 150v4 M750 150v6 M760 150v4 M770 150v6" />
      </g>
      <g fill="#fff" fillOpacity=".14" fontFamily="Caveat, cursive" fontSize="28">
        <text x="120" y="48">a² + b² = c²</text>
        <text x="380" y="120">A B C</text>
        <text x="680" y="110">1 + 2 = 3</text>
        <text x="200" y="205">π ≈ 3.14</text>
      </g>
    </svg>
  );
}

/** Illustrated schoolhouse: brick building, bell tower, clock, flag, trees and a school bus. */
export function SchoolScene({ className = "h-40 w-auto" }) {
  return (
    <svg viewBox="0 -10 320 210" className={className} aria-hidden="true">
      {/* sun + clouds */}
      <g stroke="#f9c84a" strokeWidth="3" strokeLinecap="round" opacity=".9">
        <path d="M272 14v8M272 58v8M246 40h-8M306 40h-8M254 22l5 5M290 58l-5-5M254 58l5-5M290 22l-5 5" />
      </g>
      <circle cx="272" cy="40" r="13" fill="#f9c84a" />
      <g fill="#fff" opacity=".18">
        <ellipse cx="60" cy="34" rx="26" ry="9" /><ellipse cx="78" cy="28" rx="16" ry="9" />
        <ellipse cx="214" cy="20" rx="18" ry="6" />
      </g>
      {/* ground */}
      <ellipse cx="160" cy="196" rx="190" ry="30" fill="#4d8467" />
      <ellipse cx="160" cy="198" rx="150" ry="20" fill="#5c9677" />
      {/* trees */}
      <rect x="27" y="140" width="5" height="30" rx="2" fill="#6b4a2e" />
      <circle cx="30" cy="132" r="18" fill="#2f6b4f" /><circle cx="22" cy="140" r="11" fill="#3a7d5d" />
      <rect x="282" y="146" width="5" height="26" rx="2" fill="#6b4a2e" />
      <circle cx="285" cy="138" r="15" fill="#2f6b4f" /><circle cx="292" cy="146" r="9" fill="#3a7d5d" />
      {/* bell tower */}
      <rect x="146" y="26" width="28" height="34" fill="#a3412b" />
      <path d="M142 28 160 10l18 18z" fill="#1f3466" />
      <path d="M152 48a8 8 0 0 1 16 0v6h-16z" fill="#fde9b0" />
      <path d="M156 50c0-4 8-4 8 0l1 3h-10z" fill="#db9612" />
      <path d="M160 10V-2" stroke="#e7e1d3" strokeWidth="1.5" />
      <path d="M160 -1h14l-3 4 3 4h-14z" fill="#f2b322" />
      {/* main building */}
      <rect x="70" y="92" width="180" height="82" fill="#c4553a" />
      <g stroke="#a3412b" strokeOpacity=".55" strokeWidth="1">
        <path d="M70 110h180M70 128h180M70 146h180M70 164h180" />
      </g>
      <path d="M60 94 160 50l100 44z" fill="#1f3466" />
      <path d="M60 94h200" stroke="#121d38" strokeWidth="3" />
      {/* clock */}
      <circle cx="160" cy="76" r="11" fill="#fff8e6" stroke="#f2b322" strokeWidth="2.5" />
      <path d="M160 76v-6M160 76l4 3" stroke="#1f3466" strokeWidth="1.8" strokeLinecap="round" />
      {/* windows */}
      {[84, 112, 188, 216].map((x) => (
        <g key={x}>
          {[102, 134].map((y) => (
            <g key={y}>
              <rect x={x} y={y} width="20" height="22" rx="2" fill="#fde9b0" stroke="#fff8e6" strokeWidth="2" />
              <path d={`M${x + 10} ${y}v22M${x} ${y + 11}h20`} stroke="#c4553a" strokeWidth="1.5" />
            </g>
          ))}
        </g>
      ))}
      {/* door + steps */}
      <path d="M146 174v-30a14 14 0 0 1 28 0v30z" fill="#1f3466" />
      <path d="M160 130v44" stroke="#121d38" strokeWidth="1.5" />
      <circle cx="156" cy="158" r="1.4" fill="#f2b322" /><circle cx="164" cy="158" r="1.4" fill="#f2b322" />
      <rect x="138" y="174" width="44" height="5" fill="#e7e1d3" />
      <rect x="132" y="179" width="56" height="5" fill="#d4ccb9" />
      {/* school bus */}
      <g transform="translate(214 160)">
        <rect x="0" y="0" width="62" height="24" rx="5" fill="#f2b322" />
        <rect x="0" y="12" width="62" height="3" fill="#1f1c17" opacity=".7" />
        {[5, 17, 29, 41].map((x) => <rect key={x} x={x} y="3" width="9" height="7" rx="1.5" fill="#dce4f6" />)}
        <rect x="52" y="3" width="8" height="12" rx="1.5" fill="#dce4f6" />
        <circle cx="13" cy="25" r="5" fill="#1f1c17" /><circle cx="13" cy="25" r="2" fill="#a69e8b" />
        <circle cx="49" cy="25" r="5" fill="#1f1c17" /><circle cx="49" cy="25" r="2" fill="#a69e8b" />
      </g>
      {/* path */}
      <path d="M150 184c-6 6-20 10-30 16h80c-10-6-24-10-30-16z" fill="#e7e1d3" opacity=".7" />
    </svg>
  );
}

/** Small illustration for the teacher: open book, apple and pencil on a desk. */
export function DeskScene({ className = "h-36 w-auto" }) {
  return (
    <svg viewBox="0 0 260 170" className={className} aria-hidden="true">
      <circle cx="210" cy="36" r="14" fill="#f9c84a" />
      <path d="M10 150h240" stroke="#8a6a46" strokeWidth="10" strokeLinecap="round" />
      {/* stack of books */}
      <rect x="22" y="118" width="70" height="14" rx="2" fill="#c4553a" /><rect x="22" y="118" width="6" height="14" fill="#a3412b" />
      <rect x="28" y="104" width="62" height="14" rx="2" fill="#2c4a97" /><rect x="28" y="104" width="6" height="14" fill="#1f3466" />
      <rect x="18" y="132" width="78" height="14" rx="2" fill="#33684f" /><rect x="18" y="132" width="6" height="14" fill="#1f4134" />
      {/* apple */}
      <path d="M58 104c-12 0-16-16-6-22 4-2 7 0 9 1 2-1 5-3 9-1 10 6 6 22-6 22-2 0-4-1-6-1s-4 1-6 1z" fill="#d9714f" transform="translate(-4 -2)" />
      <path d="M60 80c0-5 2-8 5-10" stroke="#6b4a2e" strokeWidth="2.5" strokeLinecap="round" fill="none" />
      <path d="M62 76c5-5 11-4 13-2-4 4-9 4-13 2z" fill="#4d8467" />
      {/* open book */}
      <path d="M110 140c20-10 40-10 60 0V70c-20-10-40-10-60 0z" fill="#fff8e6" />
      <path d="M170 140c20-10 40-10 60 0V70c-20-10-40-10-60 0z" fill="#fdf3dc" />
      <path d="M170 70v70" stroke="#d4ccb9" strokeWidth="2" />
      <g stroke="#a69e8b" strokeWidth="2" strokeLinecap="round">
        <path d="M120 84c12-5 28-5 40 0M120 96c12-5 28-5 40 0M120 108c12-5 28-5 40 0M120 120c12-5 22-5 30-2" />
        <path d="M180 84c12-5 28-5 40 0M180 96c12-5 28-5 40 0M180 108c12-5 20-5 28-2" />
      </g>
      {/* pencil */}
      <g transform="rotate(-28 200 60)">
        <rect x="150" y="54" width="70" height="11" fill="#f2b322" />
        <rect x="150" y="54" width="9" height="11" fill="#d9714f" />
        <rect x="159" y="54" width="4" height="11" fill="#a69e8b" />
        <path d="M220 54l14 5.5-14 5.5z" fill="#fde9b0" /><path d="M229 57.5l5 2-5 2z" fill="#1f1c17" />
      </g>
    </svg>
  );
}

/** Dashboard banner on a chalkboard: greeting, context line, chips and an illustration. */
export function Hero({ eyebrow, title, subtitle, children, actions, art = <SchoolScene className="h-36 w-auto md:h-44" /> }) {
  return (
    <section className="chalkboard rise relative mb-6 overflow-hidden rounded-2xl border-[6px] border-[#8a6a46] shadow-[0_10px_30px_-12px_rgba(31,28,23,0.45)]">
      <ChalkDoodles />
      <div className="relative flex flex-col gap-4 p-5 md:flex-row md:items-end md:p-7">
        <div className="min-w-0 flex-1">
          {eyebrow && <div className="font-hand text-xl text-pencil-300">{eyebrow}</div>}
          <h1 className="font-display text-3xl font-semibold leading-tight text-[#fbf7ec] md:text-4xl">{title}</h1>
          {subtitle && <p className="mt-1.5 max-w-2xl text-sm text-chalk-100/90">{subtitle}</p>}
          {children && <div className="mt-4 flex flex-wrap gap-2">{children}</div>}
          {actions && <div className="mt-4 flex flex-wrap gap-2">{actions}</div>}
        </div>
        <div className="hidden shrink-0 self-end sm:block md:-mb-7">{art}</div>
      </div>
      {/* chalk tray */}
      <div className="relative h-2.5 bg-[#6f5236]">
        <span className="absolute -top-1.5 left-10 h-2 w-8 rounded-full bg-[#fbf7ec]" />
        <span className="absolute -top-1.5 left-20 h-2 w-5 rounded-full bg-pencil-200" />
        <span className="absolute -top-2 right-16 h-3 w-12 rounded-sm bg-[#5d574a]" />
      </div>
    </section>
  );
}

/** A pill inside the hero: icon, number, label. */
export function HeroChip({ icon, value, label, tone = "chalk", to }) {
  const t = { chalk: "bg-white/10 text-[#fbf7ec] ring-white/15", warn: "bg-pencil-300/20 text-pencil-100 ring-pencil-300/40", bad: "bg-brick-400/25 text-brick-50 ring-brick-400/40" }[tone];
  const body = (
    <>
      {icon && <Icon name={icon} className="h-4 w-4 opacity-80" />}
      <span className="font-display text-lg font-semibold tabular-nums">{value}</span>
      <span className="text-xs opacity-80">{label}</span>
    </>
  );
  const cls = cx("inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 ring-1 backdrop-blur-sm transition", t, to && "hover:bg-white/20");
  return to ? <Link to={to} className={cls}>{body}</Link> : <span className={cls}>{body}</span>;
}

/** Circular progress ring (pure SVG). */
export function Ring({ value = 0, size = 120, stroke = 12, color = "#2c4a97", track = "#efe9dc", children }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div className="relative inline-grid place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track} strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} style={{ transition: "stroke-dashoffset .8s ease" }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">{children}</div>
    </div>
  );
}

/** Big tile linking to a common task. */
export function QuickAction({ to, icon, title, hint, tone = "indigo" }) {
  const t = {
    indigo: "bg-indigo-50 text-indigo-700",
    chalk: "bg-chalk-50 text-chalk-600",
    pencil: "bg-pencil-50 text-pencil-600",
    brick: "bg-brick-50 text-brick-600",
  }[tone];
  return (
    <Link to={to} className="group flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md">
      <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-lg", t)}><Icon name={icon} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold text-slate-800">{title}</span>
        {hint && <span className="block truncate text-xs text-slate-500">{hint}</span>}
      </span>
      <Icon name="arrow" className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-indigo-600" />
    </Link>
  );
}

/** Section heading inside a dashboard. */
export function SectionTitle({ children, right, icon }) {
  return (
    <div className="mb-3 mt-7 flex items-center justify-between gap-2">
      <h2 className="flex items-center gap-2 font-display text-lg font-semibold text-slate-900">
        {icon && <Icon name={icon} className="h-5 w-5 text-indigo-600" />}
        {children}
      </h2>
      {right}
    </div>
  );
}
