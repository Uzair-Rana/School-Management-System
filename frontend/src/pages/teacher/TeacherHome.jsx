import { Link } from "react-router-dom";
import TodayTimetable from "../../components/TodayTimetable";
import { Card, PageHeader, useApi } from "../../components/ui";
import { useAttendance, useLive } from "../../session";

export default function TeacherHome() {
  const att = useAttendance();
  const live = useLive("attendance", "timetable", "settings");
  const [data] = useApi("attendance/my-sections", [att.method, live]);
  const hours = att.school_starts_at ? `School hours ${String(att.school_starts_at).slice(0, 5)}–${String(att.school_ends_at || "").slice(0, 5)}` : "";
  const how = { ONLINE: "Tap a class to mark today's attendance.", BIOMETRIC: "Attendance comes from the biometric devices. Open a class to see today's punches or request a correction.", HYBRID: "Device punches fill the register first. Open a class to mark the rest." }[att.method];
  return (
    <>
      <TodayTimetable />
      <PageHeader title="Attendance to take today" subtitle={`${how}${hours ? ` · ${hours}` : ""}`} />
      {data && data.length === 0 && <Card>Nothing for you to mark today under the school's attendance rules.</Card>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {(data || []).map((s) => {
          const done = s.students && s.marked_today >= s.students;
          return (
            <Link key={`${s.section}-${s.period || 0}`} to={`/teacher/attendance/${s.section}${s.period ? `?period=${s.period}` : ""}`} className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
              <div className="flex items-center justify-between">
                <div className="text-lg font-semibold">{s.label}</div>
                <span className={done ? "text-xs font-medium text-emerald-700" : "text-xs font-medium text-amber-700"}>{done ? "Marked ✓" : `${s.marked_today}/${s.students} marked`}</span>
              </div>
              <div className="mt-1 text-sm text-slate-500">{s.period_name ? `${s.period_name} ${String(s.starts_at || "").slice(0, 5)} · ` : ""}{s.subjects.join(", ") || "Class register"} · {s.students} students</div>
            </Link>
          );
        })}
      </div>
    </>
  );
}
