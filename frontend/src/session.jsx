import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { get, loadSession, saveSession } from "./api";

const Ctx = createContext(null);

export function SessionProvider({ children }) {
  const [session, setSession] = useState(loadSession);
  const [school, setSchool] = useState(null); // /api/school: status, banner, features

  useEffect(() => {
    const onChange = () => setSession(loadSession());
    window.addEventListener("erp-session", onChange);
    return () => window.removeEventListener("erp-session", onChange);
  }, []);

  const reloadSchool = useCallback(async () => {
    if (loadSession()?.mode !== "school") return setSchool(null);
    try {
      setSchool(await get("school"));
    } catch {
      setSchool(null);
    }
  }, []);

  useEffect(() => {
    reloadSchool();
  }, [session?.access, session?.school?.schema, reloadSchool]);

  // Owner settings (attendance method, school hours, plan features...) reach every open screen
  // automatically: refresh every 60 seconds and whenever the tab regains focus.
  useEffect(() => {
    if (session?.mode !== "school") return undefined;
    const id = setInterval(reloadSchool, 60000);
    window.addEventListener("focus", reloadSchool);
    return () => {
      clearInterval(id);
      window.removeEventListener("focus", reloadSchool);
    };
  }, [session?.mode, reloadSchool]);

  // Live updates across devices: poll the agency's change counters; pages watch the topics they show.
  const [live, setLive] = useState({});
  useEffect(() => {
    if (session?.mode !== "school" || !session?.access) return undefined;
    let stop = false;
    const tick = async () => {
      try {
        const v = await get("live");
        if (!stop) setLive((old) => (JSON.stringify(old) === JSON.stringify(v) ? old : v));
      } catch {
        /* offline for a moment: next tick retries */
      }
    };
    tick();
    const id = setInterval(tick, 4000);
    window.addEventListener("focus", tick);
    return () => {
      stop = true;
      clearInterval(id);
      window.removeEventListener("focus", tick);
    };
  }, [session?.mode, session?.access]);
  // A settings change (attendance method, timings, rules...) refreshes the agency info everywhere.
  useEffect(() => {
    if (live.settings) reloadSchool();
  }, [live.settings, reloadSchool]);

  const signIn = (data, mode = "school") =>
    saveSession({ mode, access: data.access, refresh: data.refresh, user: data.user, school: data.school, impersonating: data.impersonating });
  const signOut = () => saveSession(null);
  const updateUser = (user) => saveSession({ ...loadSession(), user });

  return (
    <Ctx.Provider value={{ session, user: session?.user, school, reloadSchool, signIn, signOut, updateUser, live }}>
      {children}
    </Ctx.Provider>
  );
}

export const useSession = () => useContext(Ctx);

/** The Owner's attendance settings: { method: ONLINE|BIOMETRIC|HYBRID, label, school_starts_at, ... } */
export function useAttendance() {
  const { school } = useContext(Ctx);
  return school?.attendance || { method: "ONLINE", label: "Online" };
}

/** Version number of a live topic ("attendance", "timetable", "settings", "notices", "fees").
 *  Add it to a useApi dependency list and the page reloads when anyone, on any device, changes that data. */
export function useLive(...topics) {
  const { live } = useContext(Ctx);
  return topics.map((t) => live?.[t] ?? 0).join(".");
}

export function useFeature(key) {
  const { school } = useSession();
  return Boolean(school?.features?.[key]);
}
