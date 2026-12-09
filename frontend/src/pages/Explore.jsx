import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Card, Chip, Input, PageHeader, Stat, Tabs, cx, date, money, useApi } from "../components/ui";
import { downloadCsv, printTable } from "../components/exporters";
import { useLive } from "../session";

/** Explore: the agency class-wise, section-wise and teacher-wise, for the Owner and the Admin.
 *  Every view reads the same live records, so the numbers agree across perspectives. */

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const pct = (v) => (v == null ? "—" : `${v}%`);
const hhmm = (t) => String(t || "").slice(0, 5);

function Bar({ value, tone }) {
  const v = Math.max(0, Math.min(100, Number(value) || 0));
  const c = tone || (value == null ? "bg-slate-200" : v >= 90 ? "bg-emerald-500" : v >= 75 ? "bg-amber-500" : "bg-rose-500");
  return <span className="inline-block h-1.5 w-16 rounded bg-slate-100 align-middle"><span className={cx("block h-1.5 rounded", c)} style={{ width: `${value == null ? 0 : v}%` }} /></span>;
}

function useMonth() {
  const [sp, setSp] = useSearchParams();
  const month = sp.get("month") || "";
  const setMonth = (m) => { const n = new URLSearchParams(sp); if (m) n.set("month", m); else n.delete("month"); setSp(n, { replace: true }); };
  return [month, setMonth];
}

function MonthPicker({ month, shown, setMonth }) {
  return (
    <label className="flex items-center gap-2 text-sm text-slate-600">
      Month <Input type="month" className="w-40" value={month || shown || ""} onChange={(e) => setMonth(e.target.value)} />
    </label>
  );
}

const q = (month) => (month ? `?month=${month}` : "");

// ================================================================ overview: class-wise + teacher-wise
export default function Explore() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("view") || "classes";
  const [month, setMonth] = useMonth();
  return (
    <>
      <PageHeader title="Explore" subtitle="Everything class-wise, section-wise and teacher-wise. Click any class, section or teacher to open its own page." />
      <Tabs value={tab} onChange={(v) => { const n = new URLSearchParams(sp); n.set("view", v); setSp(n, { replace: true }); }}
        tabs={[{ value: "classes", label: "Class & section-wise" }, { value: "teachers", label: "Teacher-wise" }]} />
      {tab === "classes" ? <ClassWise month={month} setMonth={setMonth} /> : <TeacherWise month={month} setMonth={setMonth} />}
    </>
  );
}

function ClassWise({ month, setMonth }) {
  const live = useLive("attendance", "fees", "timetable");
  const [data] = useApi(`explore/classes${q(month)}`, [month, live]);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState({});
  const classes = (data?.classes || []).filter((c) => !filter || `${c.name} ${c.campus} ${c.sections.map((s) => s.label).join(" ")}`.toLowerCase().includes(filter.toLowerCase()));
  const totals = useMemo(() => (data?.classes || []).reduce((t, c) => ({
    students: t.students + c.students, billed: t.billed + Number(c.fees.billed), paid: t.paid + Number(c.fees.paid),
    sections: t.sections + c.sections.length, marked: t.marked + c.attendance.marked,
    present: t.present + c.attendance.present + c.attendance.late + c.attendance.half_day / 2,
  }), { students: 0, billed: 0, paid: 0, sections: 0, marked: 0, present: 0 }), [data]);
  const exportRows = () => [["Class", "Section", "In-charge", "Students", "Attendance %", "Fee billed", "Fee paid", "Fee due", "Lectures/week"],
    ...(data?.classes || []).flatMap((c) => c.sections.map((s) => [c.name, s.label, s.incharge_name || "", s.students, s.attendance.pct ?? "", s.fees.billed, s.fees.paid, s.fees.due, s.lectures_week]))];
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <MonthPicker month={month} shown={data?.month} setMonth={setMonth} />
        <Input placeholder="Find a class or section…" className="w-56" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <div className="ml-auto flex gap-2">
          <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={() => printTable("Classes & sections", `Month ${data?.month}`, exportRows())}>🖨 Print</button>
          <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={() => downloadCsv(`classes-${data?.month}.csv`, exportRows())}>⬇ Excel (CSV)</button>
        </div>
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Classes / sections" value={`${data?.classes.length ?? "—"} / ${totals.sections}`} />
        <Stat label="Students" value={totals.students} />
        <Stat label={`Attendance ${data?.month || ""}`} value={totals.marked ? `${Math.round((1000 * totals.present) / totals.marked) / 10}%` : "—"} />
        <Stat label="Fees paid / billed" value={money(totals.paid)} sub={`of ${money(totals.billed)} · due ${money(totals.billed - totals.paid)}`} tone={totals.billed - totals.paid > 0 ? "bad" : undefined} />
      </div>
      <div className="space-y-3">
        {!data && <Card>Loading…</Card>}
        {classes.map((c) => {
          const isOpen = open[c.id] ?? classes.length <= 6;
          return (
            <Card key={c.id} pad={false}>
              <button type="button" onClick={() => setOpen({ ...open, [c.id]: !isOpen })} className="flex w-full flex-wrap items-center gap-x-6 gap-y-1 px-4 py-3 text-left text-sm hover:bg-slate-50">
                <span className="w-40 font-semibold text-slate-900">{isOpen ? "▾" : "▸"} {c.name}{c.campus && <span className="block text-xs font-normal text-slate-500">{c.campus}</span>}</span>
                <span>{c.sections.length} section{c.sections.length === 1 ? "" : "s"}</span>
                <span>{c.students} students</span>
                <span>Attendance <b>{pct(c.attendance.pct)}</b> <Bar value={c.attendance.pct} /></span>
                <span>Today {c.today.marked ? `${c.today.present}/${c.today.marked} present` : "not marked"}</span>
                <span>Fees {money(c.fees.paid)} / {money(c.fees.billed)}{Number(c.fees.due) > 0 && <span className="ml-1 text-rose-600">({money(c.fees.due)} due)</span>}</span>
              </button>
              {isOpen && (
                <div className="overflow-x-auto border-t border-slate-100">
                  <table className="min-w-full text-sm">
                    <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                      <th className="px-4 py-2">Section</th><th>In-charge</th><th>Students</th><th>Attendance</th><th>Today</th><th>Fees paid / billed</th><th>Due</th><th>Lectures / week</th><th>Teachers</th><th></th></tr></thead>
                    <tbody>
                      {c.sections.map((s) => (
                        <tr key={s.id} className="border-t border-slate-100 hover:bg-indigo-50/40">
                          <td className="px-4 py-2 font-medium"><Link className="text-indigo-700 hover:underline" to={`/explore/sections/${s.id}${q(month)}`}>{s.label}</Link></td>
                          <td>{s.incharge ? <Link className="hover:underline" to={`/explore/teachers/${s.incharge}${q(month)}`}>{s.incharge_name}</Link> : <span className="text-amber-700">not set</span>}</td>
                          <td>{s.students}</td>
                          <td>{pct(s.attendance.pct)} <Bar value={s.attendance.pct} /></td>
                          <td>{s.today.marked ? `${s.today.present}/${s.today.marked}` : <span className="text-slate-400">—</span>}</td>
                          <td>{money(s.fees.paid)} / {money(s.fees.billed)}</td>
                          <td className={Number(s.fees.due) > 0 ? "text-rose-600" : "text-slate-400"}>{money(s.fees.due)}</td>
                          <td>{s.lectures_week || <span className="text-amber-700">empty</span>}</td>
                          <td>{s.teachers}</td>
                          <td className="pr-3 text-right"><Link className="text-xs text-indigo-700 hover:underline" to={`/explore/sections/${s.id}${q(month)}`}>Open →</Link></td>
                        </tr>
                      ))}
                      {!c.sections.length && <tr><td colSpan={10} className="px-4 py-3 text-slate-500">No sections yet.</td></tr>}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </>
  );
}

function TeacherWise({ month, setMonth }) {
  const live = useLive("attendance", "timetable", "leave", "papers");
  const [data] = useApi(`explore/teachers${q(month)}`, [month, live]);
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("name");
  const nav = useNavigate();
  const list = (data?.teachers || [])
    .filter((t) => !filter || `${t.name} ${t.email} ${t.subjects.join(" ")} ${t.classes.join(" ")}`.toLowerCase().includes(filter.toLowerCase()))
    .sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name) : (b[sort] || 0) - (a[sort] || 0)));
  const exportRows = () => [["Teacher", "Email", "Subjects", "Classes", "In-charge of", "Lectures/week", "Registers submitted", "Absent days", "Covers given", "Papers"],
    ...list.map((t) => [t.name, t.email, t.subjects.join(", "), t.classes.join(", "), t.incharge_of.join(", "), t.lectures_week, t.registers_submitted, t.absent_days, t.covers_given, t.papers])];
  const th = (key, label) => <th className="cursor-pointer px-2 py-2 hover:text-slate-800" onClick={() => setSort(key)}>{label}{sort === key ? " ▾" : ""}</th>;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <MonthPicker month={month} shown={data?.month} setMonth={setMonth} />
        <Input placeholder="Find a teacher, subject or class…" className="w-64" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <div className="ml-auto flex gap-2">
          <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={() => printTable("Teachers", `Month ${data?.month}`, exportRows())}>🖨 Print</button>
          <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={() => downloadCsv(`teachers-${data?.month}.csv`, exportRows())}>⬇ Excel (CSV)</button>
        </div>
      </div>
      <Card pad={false}>
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <th className="cursor-pointer px-4 py-2" onClick={() => setSort("name")}>Teacher{sort === "name" ? " ▾" : ""}</th><th>Subjects</th><th>Classes</th>
              {th("lectures_week", "Lectures/wk")}{th("registers_submitted", "Registers")}{th("absent_days", "Absent")}{th("covers_given", "Covers")}{th("papers", "Papers")}</tr></thead>
            <tbody>
              {!data && <tr><td className="px-4 py-3" colSpan={8}>Loading…</td></tr>}
              {list.map((t) => (
                <tr key={t.id} className="cursor-pointer border-t border-slate-100 hover:bg-indigo-50/40" onClick={() => nav(`/explore/teachers/${t.id}${q(month)}`)}>
                  <td className="px-4 py-2">
                    <div className="font-medium text-indigo-700">{t.name}{!t.active && <span className="ml-1 text-xs text-slate-400">(not active)</span>}</div>
                    <div className="text-xs text-slate-500">{t.incharge_of.length ? `In-charge: ${t.incharge_of.join(", ")}` : t.email}</div>
                  </td>
                  <td className="max-w-48 text-xs">{t.subjects.join(", ") || "—"}</td>
                  <td className="max-w-64 text-xs">{t.classes.join(", ") || "—"}</td>
                  <td className="px-2">{t.lectures_week}{t.max_per_day ? <span className="text-xs text-slate-400"> · max {t.max_per_day}/day</span> : ""}</td>
                  <td className="px-2">{t.registers_submitted}</td>
                  <td className={cx("px-2", t.absent_days && "text-rose-600")}>{t.absent_days}</td>
                  <td className="px-2">{t.covers_given}</td>
                  <td className="px-2">{t.papers}{t.pending_leave ? <Chip value="PENDING">leave pending</Chip> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

// ================================================================ one section
export function SectionPage() {
  const { id } = useParams();
  const [month, setMonth] = useMonth();
  const live = useLive("attendance", "fees", "timetable", "papers");
  const [d] = useApi(`explore/sections/${id}${q(month)}`, [id, month, live]);
  const [tt] = useApi(`timetable?section=${id}`, [id, live]);
  const [periods] = useApi("periods");
  const [tab, setTab] = useState("students");
  const [filter, setFilter] = useState("");
  if (!d) return <Card>Loading…</Card>;
  const st = d.stats;
  const students = d.students.filter((s) => !filter || `${s.name} ${s.roll} ${s.admission_no}`.toLowerCase().includes(filter.toLowerCase()));
  const studentRows = () => [["Roll", "Student", "Admission no", "Present", "Late", "Absent", "Leave", "Attendance %", "Fee billed", "Fee paid", "Fee due"],
    ...d.students.map((s) => [s.roll, s.name, s.admission_no, s.attendance.present, s.attendance.late, s.attendance.absent, s.attendance.leave, s.attendance.pct ?? "", s.fees?.billed ?? "", s.fees?.paid ?? "", s.fees?.due ?? ""])];
  const days = [...new Set((tt || []).map((e) => e.weekday))].sort();
  const cell = Object.fromEntries((tt || []).map((e) => [`${e.weekday}-${e.period}`, e]));
  return (
    <>
      <PageHeader title={d.label} subtitle={<span><Link className="text-indigo-700 hover:underline" to={`/explore${q(month)}`}>Explore</Link> › {d.class_name} › Section {d.name}</span>}
        actions={<MonthPicker month={month} shown={d.month} setMonth={setMonth} />} />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Students" value={st.students} sub={d.incharge_name ? <span>In-charge: <Link className="text-indigo-700 hover:underline" to={`/explore/teachers/${d.incharge_id}${q(month)}`}>{d.incharge_name}</Link></span> : "No in-charge yet"} />
        <Stat label={`Attendance ${d.month}`} value={pct(st.attendance.pct)} sub={`${st.students_below_75} student${st.students_below_75 === 1 ? "" : "s"} below 75%`} tone={st.attendance.pct != null && st.attendance.pct < 75 ? "bad" : undefined} />
        <Stat label="Fees paid" value={money(st.fees.paid)} sub={`of ${money(st.fees.billed)}`} />
        <Stat label="Fees due" value={money(st.fees.due)} sub={`${st.students_with_dues} student${st.students_with_dues === 1 ? "" : "s"} with dues`} tone={Number(st.fees.due) > 0 ? "bad" : undefined} />
        <Stat label="Lectures / week" value={st.lectures_week} sub={`${st.registers_submitted} registers submitted this month`} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "students", label: `Students (${st.students})` }, { value: "subjects", label: `Subjects & teachers (${d.subjects.length})` }, { value: "timetable", label: "Timetable" }, { value: "papers", label: `Exam papers (${d.papers.length})` }]} />
      {tab === "students" && (
        <Card pad={false} title={<Input placeholder="Find a student…" className="w-56" value={filter} onChange={(e) => setFilter(e.target.value)} />}
          actions={<div className="flex gap-2">
            <button className="rounded-md border border-slate-300 px-2.5 py-1 text-xs" onClick={() => printTable(`${d.label} · students`, `Month ${d.month}`, studentRows())}>🖨 Print</button>
            <button className="rounded-md border border-slate-300 px-2.5 py-1 text-xs" onClick={() => downloadCsv(`${d.label}-students-${d.month}.csv`, studentRows())}>⬇ CSV</button></div>}>
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Roll</th><th>Student</th><th>Present</th><th>Late</th><th>Absent</th><th>Leave</th><th>Attendance</th><th>Fee paid / billed</th><th>Due</th></tr></thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.id} className="border-t border-slate-100">
                    <td className="px-4 py-2 text-slate-500">{s.roll}</td>
                    <td><div className="font-medium">{s.name}</div><div className="text-xs text-slate-400">{s.admission_no}</div></td>
                    <td>{s.attendance.present}</td><td>{s.attendance.late}</td>
                    <td className={s.attendance.absent ? "text-rose-600" : ""}>{s.attendance.absent}</td><td>{s.attendance.leave}</td>
                    <td className={cx(s.attendance.pct != null && s.attendance.pct < 75 && "font-semibold text-rose-600")}>{pct(s.attendance.pct)} <Bar value={s.attendance.pct} /></td>
                    <td>{s.fees ? `${money(s.fees.paid)} / ${money(s.fees.billed)}` : <span className="text-slate-400">no voucher</span>}</td>
                    <td className={s.fees && Number(s.fees.due) > 0 ? "text-rose-600" : "text-slate-400"}>{s.fees ? money(s.fees.due) : "—"}</td>
                  </tr>
                ))}
                {!students.length && <tr><td colSpan={9} className="px-4 py-3 text-slate-500">No students.</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {tab === "subjects" && (
        <Card pad={false}>
          <table className="min-w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Subject</th><th>Teacher</th><th>Lectures / week</th><th>Also taught by (cover / split days)</th></tr></thead>
            <tbody>
              {d.subjects.map((s) => (
                <tr key={s.subject} className="border-t border-slate-100">
                  <td className="px-4 py-2 font-medium">{s.subject}</td>
                  <td><Link className="text-indigo-700 hover:underline" to={`/explore/teachers/${s.teacher_id}${q(month)}`}>{s.teacher}</Link></td>
                  <td className={cx(s.target && s.lessons_week !== s.target && "font-semibold text-amber-700")}>{s.lessons_week}{s.target ? ` / ${s.target}` : ""}</td>
                  <td className="text-xs text-slate-500">{s.also_taught_by.join(", ") || "—"}</td>
                </tr>
              ))}
              {!d.subjects.length && <tr><td colSpan={4} className="px-4 py-3 text-slate-500">No subject teachers yet (Classes & subjects → Subjects & teachers).</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
      {tab === "timetable" && (
        <Card pad={false}>
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Period</th>{days.map((x) => <th key={x} className="px-2">{DAYS[x]}</th>)}</tr></thead>
              <tbody>
                {(periods || []).map((p) => (
                  <tr key={p.id} className="border-t border-slate-100">
                    <td className="px-4 py-2"><div className="font-medium">{p.name}</div><div className="text-xs text-slate-500">{hhmm(p.starts_at)}–{hhmm(p.ends_at)}</div></td>
                    {days.map((x) => { const e = cell[`${x}-${p.id}`]; return <td key={x} className="px-2 py-1.5">{p.is_break ? <span className="text-xs text-slate-400">Break</span> : e ? <div className="rounded bg-indigo-50 px-2 py-1"><div className="font-medium">{e.subject_name}</div><Link className="text-xs text-slate-600 hover:underline" to={`/explore/teachers/${e.teacher}${q(month)}`}>{e.teacher_name}</Link></div> : <span className="text-xs text-slate-300">—</span>}</td>; })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!days.length && <p className="px-4 py-3 text-sm text-slate-500">No timetable yet.</p>}
        </Card>
      )}
      {tab === "papers" && <PaperList papers={d.papers} showTeacher />}
    </>
  );
}

function PaperList({ papers, showTeacher, showSection }) {
  return (
    <Card pad={false}>
      <table className="min-w-full text-sm">
        <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Paper</th>{showSection && <th>Class</th>}{showTeacher && <th>Teacher</th>}<th>Exam date</th><th>Status</th></tr></thead>
        <tbody>
          {papers.map((p) => (
            <tr key={p.id} className="border-t border-slate-100">
              <td className="px-4 py-2 font-medium">{p.title}</td>{showSection && <td>{p.section}</td>}{showTeacher && <td>{p.teacher}</td>}
              <td>{date(p.exam_date)}</td><td><Chip>{p.status}</Chip></td>
            </tr>
          ))}
          {!papers.length && <tr><td colSpan={5} className="px-4 py-3 text-slate-500">No exam papers yet.</td></tr>}
        </tbody>
      </table>
    </Card>
  );
}

// ================================================================ one teacher
export function TeacherPage() {
  const { id } = useParams();
  const [month, setMonth] = useMonth();
  const live = useLive("attendance", "timetable", "leave", "papers");
  const [d] = useApi(`explore/teachers/${id}${q(month)}`, [id, month, live]);
  const [tab, setTab] = useState("classes");
  if (!d) return <Card>Loading…</Card>;
  const st = d.stats;
  const days = [...new Set(d.timetable.map((e) => e.weekday))].sort();
  const periods = [...new Map(d.timetable.map((e) => [e.period_number, e])).values()].sort((a, b) => a.period_number - b.period_number);
  const cell = Object.fromEntries(d.timetable.map((e) => [`${e.weekday}-${e.period_number}`, e]));
  const ttRows = () => [["Period", ...days.map((x) => DAYS[x])], ...periods.map((p) => [`${p.period} ${hhmm(p.starts_at)}`, ...days.map((x) => (cell[`${x}-${p.period_number}`] ? `${cell[`${x}-${p.period_number}`].section}\n${cell[`${x}-${p.period_number}`].subject}` : ""))])];
  return (
    <>
      <PageHeader title={d.name} subtitle={<span><Link className="text-indigo-700 hover:underline" to={`/explore?view=teachers${month ? `&month=${month}` : ""}`}>Explore</Link> › Teachers · {d.email}{d.phone ? ` · ${d.phone}` : ""}{d.campus ? ` · ${d.campus}` : ""}{!d.active && " · not active"}</span>}
        actions={<MonthPicker month={month} shown={d.month} setMonth={setMonth} />} />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Lectures / week" value={st.lectures_week} sub={`busiest day ${st.busiest_day}${d.max_per_day ? ` · max ${d.max_per_day}/day` : ""}`} />
        <Stat label="Classes" value={st.classes} sub={`${st.students_taught} students taught`} />
        <Stat label={`Registers ${d.month}`} value={st.registers_submitted} />
        <Stat label="Absent days" value={st.absent_days} sub={`${st.covered_for_them} lecture${st.covered_for_them === 1 ? "" : "s"} covered for them`} tone={st.absent_days ? "bad" : undefined} />
        <Stat label="Covers given" value={st.covers_given} sub={d.off_days.length ? `Off on ${d.off_days.map((x) => DAYS[x]).join(", ")}` : "No days off"} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "classes", label: `Classes (${d.sections.length})` }, { value: "timetable", label: "Timetable" }, { value: "registers", label: `Registers (${d.registers.length})` }, { value: "leave", label: `Leave & absence (${d.leave.length + d.absences.length})` }, { value: "papers", label: `Exam papers (${d.papers.length})` }]} />
      {tab === "classes" && (
        <Card pad={false}>
          <table className="min-w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Class</th><th>Subjects</th><th>Lectures / week</th><th>Students</th><th>Class attendance</th></tr></thead>
            <tbody>
              {d.sections.map((s) => (
                <tr key={s.id} className="border-t border-slate-100">
                  <td className="px-4 py-2"><Link className="font-medium text-indigo-700 hover:underline" to={`/explore/sections/${s.id}${q(month)}`}>{s.label}</Link>{s.incharge && <span className="ml-2"><Chip value="ACTIVE">in-charge</Chip></span>}</td>
                  <td className="text-xs">{s.subjects.join(", ")}</td><td>{s.lectures_week}</td><td>{s.students}</td>
                  <td>{pct(s.attendance_pct)} <Bar value={s.attendance_pct} /></td>
                </tr>
              ))}
              {!d.sections.length && <tr><td colSpan={5} className="px-4 py-3 text-slate-500">Not teaching any class yet.</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
      {tab === "timetable" && (
        <Card pad={false} actions={<div className="flex gap-2">
          <button className="rounded-md border border-slate-300 px-2.5 py-1 text-xs" onClick={() => printTable(`Timetable · ${d.name}`, `${st.lectures_week} lectures a week`, ttRows())}>🖨 Print</button>
          <button className="rounded-md border border-slate-300 px-2.5 py-1 text-xs" onClick={() => downloadCsv(`timetable-${d.name}.csv`, ttRows())}>⬇ CSV</button></div>} title="Weekly timetable">
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Period</th>{days.map((x) => <th key={x} className="px-2">{DAYS[x]}</th>)}</tr></thead>
              <tbody>
                {periods.map((p) => (
                  <tr key={p.period_number} className="border-t border-slate-100">
                    <td className="px-4 py-2"><div className="font-medium">{p.period}</div><div className="text-xs text-slate-500">{hhmm(p.starts_at)}–{hhmm(p.ends_at)}</div></td>
                    {days.map((x) => { const e = cell[`${x}-${p.period_number}`]; return <td key={x} className="px-2 py-1.5">{e ? <div className="rounded bg-emerald-50 px-2 py-1"><div className="font-medium">{e.section}</div><div className="text-xs text-slate-600">{e.subject}</div></div> : <span className="text-xs text-slate-300">Free</span>}</td>; })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!d.timetable.length && <p className="px-4 py-3 text-sm text-slate-500">No lectures in the timetable.</p>}
        </Card>
      )}
      {tab === "registers" && (
        <Card pad={false}>
          <table className="min-w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500"><th className="px-4 py-2">Date</th><th>Class</th><th>Period</th><th>Submitted</th></tr></thead>
            <tbody>
              {d.registers.map((r, i) => <tr key={i} className="border-t border-slate-100"><td className="px-4 py-2">{date(r.date)}</td><td>{r.section}</td><td>{r.period || "Whole day"}</td><td className="text-xs text-slate-500">{new Date(r.submitted_at).toLocaleString()}</td></tr>)}
              {!d.registers.length && <tr><td colSpan={4} className="px-4 py-3 text-slate-500">No registers submitted in {d.month}.</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
      {tab === "leave" && (
        <div className="grid gap-3 md:grid-cols-2">
          <Card title="Leave applications">
            <ul className="space-y-2 text-sm">
              {d.leave.map((l) => <li key={l.id} className="flex items-start justify-between gap-2"><span><b>{l.type}</b> · {date(l.from)}{l.to && l.to !== l.from ? ` – ${date(l.to)}` : ""}<span className="block text-xs text-slate-500">{l.message}</span></span><Chip value={l.status === "APPROVED" ? "ACTIVE" : l.status === "REJECTED" ? "FAILED" : l.status}>{l.status.toLowerCase()}</Chip></li>)}
              {!d.leave.length && <li className="text-slate-500">None.</li>}
            </ul>
          </Card>
          <Card title="Days absent">
            <ul className="space-y-1 text-sm">
              {d.absences.map((a, i) => <li key={i}>{date(a.date)} <span className="text-xs text-slate-500">· {a.source === "LEAVE" ? "approved leave" : "marked absent"}{a.reason ? ` · ${a.reason}` : ""}</span></li>)}
              {!d.absences.length && <li className="text-slate-500">None.</li>}
            </ul>
          </Card>
        </div>
      )}
      {tab === "papers" && <PaperList papers={d.papers} showSection />}
    </>
  );
}
