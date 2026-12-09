import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { homeFor } from "../components/Shell";
import { Alert, Button, Field, Input, useAction } from "../components/ui";
import { useSession } from "../session";

const DEMO = ["owner", "admin", "teacher", "parent", "student"];

/** An agency's own address: app.yourdomain.pk/a/<url-name>. Shows the agency's name and logs into it. */
export default function AgencyLogin() {
  const { slug } = useParams();
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [agency, setAgency] = useState(null);
  const [missing, setMissing] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  useEffect(() => {
    api(`agencies/${slug}`, { anonymous: true }).then(setAgency).catch((e) => setMissing(e.message));
  }, [slug]);

  const login = (em, pw) =>
    run(async () => {
      const data = await api("auth/login", { method: "POST", anonymous: true, body: { email: em, password: pw, school: agency.schema } });
      if (data.choose_school) throw new Error("This account does not belong to this agency.");
      signIn(data, "school");
      navigate(homeFor({ mode: "school", user: data.user }));
    });

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-indigo-50 via-white to-slate-100 p-4">
      <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-7 shadow-lg">
        {missing ? (
          <>
            <h1 className="text-xl font-semibold">Agency not found</h1>
            <p className="mt-2 text-sm text-slate-500">No agency uses the address “{slug}”. Check the link you were given.</p>
            <Link to="/login" className="mt-4 block text-sm text-indigo-600 hover:underline">Go to the main login</Link>
          </>
        ) : !agency ? (
          <p className="text-sm text-slate-500">Loading…</p>
        ) : (
          <>
            <div className="mb-5 text-center">
              <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-indigo-600 text-xl font-bold text-white">
                {agency.name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase()}
              </div>
              <h1 className="mt-3 text-xl font-semibold">{agency.name}</h1>
              {agency.city && <p className="text-sm text-slate-500">{agency.city}</p>}
            </div>
            <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), login(email, password))}>
              <Field label="Email"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
              <Field label="Password"><Input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
              <Alert>{error}</Alert>
              <Button className="w-full" disabled={busy}>{busy ? "Logging in…" : `Log in to ${agency.name}`}</Button>
            </form>
            {import.meta.env.DEV && agency.schema === "s_demo" && (
              <div className="mt-4 border-t border-slate-100 pt-3">
                <p className="mb-2 text-xs text-slate-500">Demo: one click</p>
                <div className="flex flex-wrap gap-1.5">
                  {DEMO.map((r) => (
                    <Button key={r} size="sm" variant="secondary" disabled={busy} onClick={() => login(`${r}@demo.pk`, "Demo-2026!")}>
                      {r[0].toUpperCase() + r.slice(1)}
                    </Button>
                  ))}
                </div>
              </div>
            )}
            <Link to="/forgot" className="mt-4 block text-center text-xs text-slate-500 hover:underline">Forgot password?</Link>
          </>
        )}
      </div>
    </div>
  );
}
