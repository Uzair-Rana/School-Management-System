import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { homeFor } from "../components/Shell";
import { Alert, Button, Field, Input, useAction } from "../components/ui";
import { useSession } from "../session";
import { AuthLayout, AuthSheet } from "./Auth";
import { Crest } from "../components/visuals";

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
    <AuthLayout brand={agency?.name || "School ERP"} tagline={agency?.city || undefined}>
      <AuthSheet eyebrow={missing ? "Hmm…" : "Welcome back"} title={missing ? "School not found" : agency ? "Log in" : "Loading…"}
        subtitle={missing ? `No school uses the address “${slug}”. Check the link you were given.` : agency ? undefined : ""}>
        {missing ? (
          <Link to="/login" className="block text-sm font-medium text-indigo-700 hover:underline">Go to the main login</Link>
        ) : !agency ? null : (
          <>
            <div className="mb-5 flex items-center gap-3 rounded-xl bg-slate-50 p-3">
              <Crest name={agency.name} className="h-12 w-12 shrink-0" />
              <div className="min-w-0">
                <div className="truncate font-display text-lg font-semibold">{agency.name}</div>
                {agency.city && <div className="text-sm text-slate-500">{agency.city}</div>}
              </div>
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
      </AuthSheet>
    </AuthLayout>
  );
}
