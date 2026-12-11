import { Link } from "react-router-dom";
import Icon from "../../components/icons";
import TodayTimetable from "../../components/TodayTimetable";
import { Card, cx, useApi } from "../../components/ui";
import { DeskScene, Hero, HeroChip, Ring, SectionTitle, firstName, greeting } from "../../components/visuals";
import { useAttendance, useLive, useSession } from "../../session";

const COLORS = ["#2c4a97", "#33684f", "#c4553a", "#db9612", "#6382cb", "#4d8467"];

export default function TeacherHome() {
  const { user } = useSession();
  const att = useAttendance();
  const live = useLive("attendance", "timetable", "settings");
  const [data] = useApi("attendance/my-sections", [att.method, live]);
  const hours = att.school_starts_at ? `School hours ${String(att.school_starts_at).slice(0, 5)}–${String(att.school_ends_at || "").slice(0, 5)}` : "";
  const how = { ONLINE: "Tap a class to mark today's attendance.", BIOMETRIC: "Attendance comes from the biometric devices. Open a class to see today's punches or request a correction.", HYBRID: "Device punches fill the register first. Open a class to mark the rest." }[att.method];
  const list = data || [];
  const done = list.filter((s) => s.students && s.marked_today >= s.students).length;
  const students = list.reduce((a, s) => a + (s.students || 0), 0);

  return (
    <>
      <Hero
        eyebrow={`${greeting()}, ${firstName(user)}!`}
        title={list.length ? `${list.length - done} class${list.length - done === 1 ? "" : "es"} to mark today` : "Your classes"}
        subtitle={[how, hours].filter(Boolean).join(" · ")}
        art={<DeskScene className="h-32 w-auto md:h-40" />}
      >
        <HeroChip icon="book" value={list.length} label="classes today" />
        <HeroChip icon="check" value={done} label="registers done" />
        <HeroChip icon="student" value={students} label="students" />
      </Hero>

      <TodayTimetable />

      <SectionTitle icon="check">Attendance to take today</SectionTitle>
      {data && data.length === 0 && <Card>Nothing for you to mark today under the school's attendance rules.</Card>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((s, i) => {
          const complete = s.students && s.marked_today >= s.students;
          const pct = s.students ? Math.round((100 * s.marked_today) / s.students) : 0;
          const color = COLORS[i % COLORS.length];
          return (
            <Link key={`${s.section}-${s.period || 0}`} to={`/teacher/attendance/${s.section}${s.period ? `?period=${s.period}` : ""}`}
              className="rise group relative overflow-hidden rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
              {/* notebook spine */}
              <span className="absolute inset-y-0 left-0 w-1.5" style={{ background: color }} />
              <div className="flex items-start gap-4 pl-1">
                <Ring value={pct} size={64} stroke={7} color={complete ? "#33684f" : color}>
                  {complete ? <Icon name="check" className="h-5 w-5 text-chalk-500" /> : <span className="text-xs font-bold tabular-nums">{pct}%</span>}
                </Ring>
                <div className="min-w-0 flex-1">
                  <div className="font-display text-lg font-semibold text-slate-900">{s.label}</div>
                  <div className="mt-0.5 truncate text-sm text-slate-500">{s.subjects.join(", ") || "Class register"}</div>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                    {s.period_name && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
                        <Icon name="clock" className="h-3 w-3" />{s.period_name} {String(s.starts_at || "").slice(0, 5)}
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-slate-600"><Icon name="student" className="h-3 w-3" />{s.students}</span>
                    <span className={cx("ml-auto font-semibold", complete ? "text-chalk-500" : "text-pencil-600")}>{complete ? "Marked ✓" : `${s.marked_today}/${s.students} marked`}</span>
                  </div>
                </div>
              </div>
            </Link>
          );
        })}
      </div>
    </>
  );
}
