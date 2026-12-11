import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useSession } from "../session";
import { cx } from "./ui";
import Icon from "./icons";
import { Crest, longDate } from "./visuals";

export const NAV = {
  console: [
    ["/console", "Home"],
    ["/console/schools", "Agencies"],
    ["/console/plans", "Plans & pricing"],
    ["/console/invoices", "Invoices"],
    ["/console/settings", "Settings & team"],
  ],
  OWNER: [
    ["/owner", "Dashboard"],
    ["/explore", "Explore classes & teachers"],
    ["/owner/announcements", "Announcements"],
    ["/owner/admins", "Admins"],
    ["/owner/campuses", "Campuses"],
    ["/holidays", "Holidays"],
    ["/owner/billing", "Plans & billing"],
    ["/owner/settings", "Settings"],
    ["/audit", "Activity log", "audit_log"],
  ],
  ADMIN: [
    ["/admin", "Home"],
    ["/explore", "Explore"],
    ["/admin/students", "Students"],
    ["/admin/teachers", "Teachers"],
    ["/admin/classes", "Classes & subjects"],
    ["/admin/timetable", "Timetable"],
    ["/admin/cover", "Cover & leave"],
    ["/holidays", "Holidays"],
    ["/admin/papers", "Exam papers", "paper_vault"],
    ["/admin/attendance", "Attendance"],
    ["/admin/fees", "Fees"],
    ["/admin/notices", "Notices"],
    ["/admin/messages", "Messages"],
    ["/admin/settings", "Settings"],
    ["/audit", "Activity log", "audit_log"],
  ],
  TEACHER: [
    ["/teacher", "My classes"],
    ["/teacher/history", "My history"],
    ["/leave", "Leave & messages"],
    ["/teacher/corrections", "Corrections"],
    ["/teacher/papers", "Exam papers", "paper_vault"],
    ["/notices", "Notices"],
  ],
  PARENT: [
    ["/family", "My children"],
    ["/leave", "Leave & messages"],
    ["/notices", "Notices"],
  ],
  STUDENT: [
    ["/family", "My school"],
    ["/leave", "Leave & messages"],
    ["/notices", "Notices"],
  ],
};

export function homeFor(session) {
  if (!session) return "/login";
  if (session.mode === "console") return "/console";
  return NAV[session.user?.role]?.[0]?.[0] || "/login";
}

const ICONS = {
  "/console": "home", "/console/schools": "building", "/console/plans": "layers", "/console/invoices": "invoice", "/console/settings": "settings",
  "/owner": "chart", "/explore": "compass", "/owner/announcements": "megaphone", "/owner/admins": "shield", "/owner/campuses": "building",
  "/holidays": "sun", "/owner/billing": "card", "/owner/settings": "settings", "/audit": "history",
  "/admin": "home", "/admin/students": "student", "/admin/teachers": "teacher", "/admin/classes": "book", "/admin/timetable": "clock",
  "/admin/cover": "swap", "/admin/papers": "file", "/admin/attendance": "check", "/admin/fees": "coins", "/admin/notices": "bell",
  "/admin/messages": "mail", "/admin/settings": "settings",
  "/teacher": "book", "/teacher/history": "history", "/leave": "mail", "/teacher/corrections": "check", "/teacher/papers": "file", "/notices": "bell",
  "/family": "family",
};

const initialsOf = (u) => (u?.full_name || u?.email || "?").split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");

export default function Shell() {
  const { session, user, school, signOut } = useSession();
  const navigate = useNavigate();
  const isConsole = session?.mode === "console";
  const items = isConsole ? NAV.console : NAV[user?.role] || [];
  const status = school?.subscription_status;
  const limited = ["SUSPENDED", "INVITED"].includes(status);
  const schoolName = isConsole ? "School ERP" : school?.name || session?.school?.name || "";
  const logOut = () => {
    signOut();
    navigate(isConsole && !import.meta.env.DEV ? "/console/login" : "/login");
  };

  return (
    <div className="flex min-h-screen">
      <aside className="chalkboard sticky top-0 hidden h-screen w-64 shrink-0 flex-col text-chalk-100 md:flex">
        <div className="flex items-center gap-3 px-4 pb-4 pt-5">
          <Crest name={schoolName} className="h-11 w-11 shrink-0 drop-shadow" />
          <div className="min-w-0">
            <div className="truncate font-display text-[17px] font-semibold leading-tight text-[#fbf7ec]" title={schoolName}>{schoolName}</div>
            <div className="mt-0.5 font-hand text-base leading-none text-pencil-300">
              {isConsole ? "Platform console" : `${(user?.role || "").toLowerCase()}${school?.plan ? ` · ${school.plan}` : ""}`}
            </div>
          </div>
        </div>
        <div className="mx-4 border-t border-dashed border-white/15" />
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3">
          {items
            .filter(([to]) => !limited || to === "/owner/billing")
            .map(([to, label, feature]) => {
              const locked = feature && school?.features && !school.features[feature];
              return (
                <NavLink key={to} to={to} end={to.split("/").length <= 2}
                  className={({ isActive }) => cx("group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                    isActive ? "bg-[#fbf7ec] font-semibold text-chalk-800 shadow-sm" : "text-chalk-100/80 hover:bg-white/8 hover:text-white")}>
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute -left-3 top-1.5 bottom-1.5 w-1 rounded-r bg-pencil-400" />}
                      <Icon name={ICONS[to]} className={cx("h-[18px] w-[18px] shrink-0", isActive ? "text-indigo-700" : "opacity-75 group-hover:opacity-100")} />
                      <span className="flex-1 truncate">{label}</span>
                      {locked && <Icon name="lock" className="h-3.5 w-3.5 opacity-60" />}
                    </>
                  )}
                </NavLink>
              );
            })}
        </nav>
        <div className="m-3 rounded-xl bg-black/20 p-3 ring-1 ring-white/10">
          <div className="flex items-center gap-3">
            <NavLink to={isConsole ? "/console" : "/profile"} className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-pencil-300 text-sm font-bold text-chalk-900">
              {initialsOf(user)}
            </NavLink>
            <div className="min-w-0 flex-1">
              <NavLink to={isConsole ? "/console" : "/profile"} className="block truncate text-sm font-semibold text-white hover:underline">
                {user?.full_name || user?.email}
              </NavLink>
              <div className="truncate text-[11px] text-chalk-100/60">{user?.email}</div>
            </div>
            <button onClick={logOut} title="Log out" aria-label="Log out" className="rounded-lg p-1.5 text-chalk-100/70 hover:bg-white/10 hover:text-brick-100">
              <Icon name="logout" className="h-4 w-4" />
            </button>
          </div>
        </div>
        {/* chalk tray */}
        <div className="relative h-3 bg-[#6f5236]">
          <span className="absolute -top-1.5 left-8 h-2 w-9 rounded-full bg-[#fbf7ec]" />
          <span className="absolute -top-1.5 left-20 h-2 w-5 rounded-full bg-pencil-200" />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile nav */}
        <div className="chalkboard flex items-center gap-2 px-3 py-2 md:hidden">
          <Crest name={schoolName} className="h-8 w-8 shrink-0" />
          <div className="flex flex-1 gap-1 overflow-x-auto">
            {items.map(([to, label]) => (
              <NavLink key={to} to={to} end className={({ isActive }) => cx("flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs", isActive ? "bg-[#fbf7ec] font-semibold text-chalk-800" : "text-chalk-100/80")}>
                <Icon name={ICONS[to]} className="h-3.5 w-3.5" />
                {label}
              </NavLink>
            ))}
          </div>
          <button className="p-1 text-chalk-100/80" onClick={logOut} aria-label="Log out"><Icon name="logout" className="h-4 w-4" /></button>
        </div>
        {/* Top bar */}
        <div className="hidden items-center justify-between border-b border-slate-200/80 bg-[#fbf8f1]/80 px-6 py-2.5 backdrop-blur md:flex">
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Icon name="calendar" className="h-4 w-4 text-indigo-600" />
            {longDate()}
          </div>
          {!isConsole && school?.subscription_status && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-600 ring-1 ring-slate-200">
              <span className={cx("h-2 w-2 rounded-full", ["ACTIVE", "TRIAL"].includes(status) ? "bg-chalk-400" : "bg-pencil-400")} />
              {school.plan || "Plan"} · {String(status).toLowerCase().replace(/_/g, " ")}
            </span>
          )}
        </div>
        {session?.impersonating && (
          <div className="bg-violet-600 px-4 py-1.5 text-center text-xs text-white">
            Support session: you are logged in as this school's Owner. Every action is audited.
          </div>
        )}
        {school?.platform_banner && <div className="bg-slate-800 px-4 py-1.5 text-center text-xs text-white">{school.platform_banner}</div>}
        {school?.attendance?.holiday_today && (
          <div className="bg-rose-600 px-4 py-2 text-center text-sm font-medium text-white">🎉 Today is a holiday: {school.attendance.holiday_today}. No classes or attendance today.</div>
        )}
        {!school?.attendance?.holiday_today && school?.attendance?.upcoming_holidays?.[0] && (
          <div className="bg-rose-50 px-4 py-1.5 text-center text-xs text-rose-800">
            🎉 Next holiday: {school.attendance.upcoming_holidays[0].name} · {new Date(`${school.attendance.upcoming_holidays[0].date}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}
          </div>
        )}
        {school?.banner && (
          <div className={cx("px-4 py-2 text-center text-sm", status === "TRIAL" ? "bg-blue-50 text-blue-800" : "bg-amber-50 text-amber-900")}>
            {school.banner}{" "}
            {user?.role === "OWNER" && status !== "TRIAL" && (
              <NavLink to="/owner/billing" className="font-semibold underline">
                Renew now
              </NavLink>
            )}
            {user?.role === "ADMIN" && status !== "TRIAL" && <span>Ask the Owner to renew.</span>}
          </div>
        )}
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-7">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
