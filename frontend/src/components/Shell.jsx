import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useSession } from "../session";
import { cx } from "./ui";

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

export default function Shell() {
  const { session, user, school, signOut } = useSession();
  const navigate = useNavigate();
  const isConsole = session?.mode === "console";
  const items = isConsole ? NAV.console : NAV[user?.role] || [];
  const status = school?.subscription_status;
  const limited = ["SUSPENDED", "INVITED"].includes(status);

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white md:flex">
        <div className="border-b border-slate-100 px-4 py-4">
          <div className="text-xs font-medium uppercase tracking-wide text-indigo-600">{isConsole ? "Platform console" : `${user?.role?.toLowerCase()} · ${school?.plan || ""}`}</div>
          <div className="mt-0.5 truncate font-semibold" title={school?.name}>{isConsole ? "School ERP" : school?.name || session?.school?.name}</div>
        </div>
        <nav className="flex-1 space-y-0.5 p-2">
          {items
            .filter(([to]) => !limited || to === "/owner/billing")
            .map(([to, label, feature]) => {
              const locked = feature && school?.features && !school.features[feature];
              return (
                <NavLink key={to} to={to} end={to.split("/").length <= 2} className={({ isActive }) => cx("flex items-center justify-between rounded-md px-3 py-2 text-sm", isActive ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-50 hover:text-slate-900")}>
                  {label}
                  {locked && <span title="Not in your plan" className="text-xs">🔒</span>}
                </NavLink>
              );
            })}
        </nav>
        <div className="border-t border-slate-100 p-3 text-sm">
          <NavLink to={isConsole ? "/console" : "/profile"} className="block truncate font-medium text-slate-800">
            {user?.full_name || user?.email}
          </NavLink>
          <div className="truncate text-xs text-slate-500">{user?.email}</div>
          <button
            className="mt-2 text-xs font-medium text-slate-500 hover:text-rose-600"
            onClick={() => {
              signOut();
              navigate(isConsole && !import.meta.env.DEV ? "/console/login" : "/login");
            }}
          >
            Log out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile nav */}
        <div className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-2 py-2 md:hidden">
          {items.map(([to, label]) => (
            <NavLink key={to} to={to} end className={({ isActive }) => cx("whitespace-nowrap rounded px-2.5 py-1 text-xs", isActive ? "bg-indigo-50 text-indigo-700" : "text-slate-600")}>
              {label}
            </NavLink>
          ))}
          <button className="ml-auto px-2 text-xs text-slate-500" onClick={() => (signOut(), navigate("/login"))}>
            Log out
          </button>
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
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
