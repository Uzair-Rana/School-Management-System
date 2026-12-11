import { useEffect, useState } from "react";
import { useApi, cx } from "./ui";
import { useLive } from "../session";
import Icon from "./icons";

const hhmm = (t) => String(t || "").slice(0, 5);
const nowHHMM = () => new Date().toTimeString().slice(0, 5);

/** Top-of-dashboard card: today's timetable for the signed-in teacher, student or parent's child.
 *  Highlights the period in progress and the next one; updates live when the Admin edits the timetable. */
export default function TodayTimetable() {
  const version = useLive("timetable");
  const [data] = useApi("timetable/today", [version]);
  const [now, setNow] = useState(nowHHMM());
  useEffect(() => {
    const id = setInterval(() => setNow(nowHHMM()), 30000);
    return () => clearInterval(id);
  }, []);
  if (!data?.groups) return null;
  if (data.holiday)
    return (
      <div className="mb-5 rounded-xl border border-brick-100 bg-brick-50 px-4 py-3 text-sm text-brick-600">
        🎉 <b>Holiday: {data.holiday}</b> — no classes today.
      </div>
    );
  if (!data.groups.length || data.groups.every((g) => !g.rows.length))
    return (
      <div className="mb-5 flex items-center gap-2 rounded-xl border border-dashed border-slate-300 bg-white/70 px-4 py-3 text-sm text-slate-500">
        <Icon name="calendar" className="h-4 w-4" /> No timetable for {data.weekday}.
      </div>
    );

  return (
    <div className="mb-5 space-y-3">
      {data.groups.filter((g) => g.rows.length).map((g) => {
        const current = g.rows.findIndex((r) => hhmm(r.starts_at) <= now && now < hhmm(r.ends_at));
        const next = g.rows.findIndex((r) => hhmm(r.starts_at) > now);
        return (
          <section key={g.title} className="ruled rise overflow-hidden rounded-xl border border-slate-200 shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-2 py-3 pl-12 pr-4">
              <h2 className="flex items-center gap-2 font-display text-base font-semibold text-slate-900">
                <Icon name="clock" className="h-4 w-4 text-indigo-600" /> {g.title} <span className="font-hand text-lg font-normal text-brick-500">{data.weekday}</span>
              </h2>
              {current >= 0 ? (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-chalk-500 px-2.5 py-0.5 text-xs font-semibold text-white"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-white" />Now: {g.rows[current].subject}</span>
              ) : next >= 0 ? (
                <span className="rounded-full bg-indigo-600 px-2.5 py-0.5 text-xs font-semibold text-white">Next: {g.rows[next].subject} at {hhmm(g.rows[next].starts_at)}</span>
              ) : (
                <span className="text-xs text-slate-500">Classes are over for today</span>
              )}
            </header>
            <div className="flex gap-2 overflow-x-auto pb-4 pl-12 pr-4 pt-1">
              {g.rows.map((r, i) => (
                <div key={i} className={cx("min-w-40 shrink-0 rounded-lg border px-3 py-2 text-xs shadow-sm",
                  i === current ? "border-chalk-400 bg-chalk-50 ring-2 ring-chalk-100" : i === next ? "border-pencil-300 bg-pencil-50" : "border-slate-200 bg-white",
                  current >= 0 && i < current && "opacity-60")}>
                  <div className="font-medium text-slate-500">{r.period} · {hhmm(r.starts_at)}–{hhmm(r.ends_at)}</div>
                  <div className="mt-0.5 font-display text-[15px] font-semibold text-slate-900">{r.subject}</div>
                  <div className="text-slate-600">{r.with}{r.room ? ` · ${r.room}` : ""}</div>
                  {r.cover && <div className="mt-1 inline-block rounded bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-800">COVER</div>}
                </div>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
