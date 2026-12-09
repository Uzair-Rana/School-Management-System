import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { homeFor } from "../components/Shell";
import { Alert, Button, Field, Input, Textarea, useAction } from "../components/ui";
import { useSession } from "../session";

export function AuthCard({ title, subtitle, children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-indigo-50 via-white to-slate-100 p-4">
      <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-7 shadow-lg">
        <div className="mb-5">
          <div className="text-xs font-semibold uppercase tracking-wider text-indigo-600">School ERP</div>
          <h1 className="mt-1 text-xl font-semibold">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        </div>
        {children}
      </div>
    </div>
  );
}

// One-click demo logins. Only bundled in development (import.meta.env.DEV); a production
// build shows the normal email + password form. Accounts come from `manage.py seed_demo`.
const DEMO_PASSWORD = "Demo-2026!";
const DEMO_ROLES = [
  { label: "Owner", email: "owner@demo.pk", hint: "Billing, admins, money view" },
  { label: "Admin", email: "admin@demo.pk", hint: "Students, teachers, fees" },
  { label: "Teacher", email: "teacher@demo.pk", hint: "Mark attendance" },
  { label: "Parent", email: "parent@demo.pk", hint: "Two children, pay fees" },
  { label: "Student", email: "student@demo.pk", hint: "Attendance and fees" },
];
const CONSOLE_DEMO = { email: "admin@example.com", password: "ChangeMe-2026!" };

function DemoLogin({ onUseForm }) {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();

  const enterSchool = (email) =>
    run(async () => {
      const data = await api("auth/login", { method: "POST", anonymous: true, body: { email, password: DEMO_PASSWORD } });
      signIn(data, "school");
      navigate(homeFor({ mode: "school", user: data.user }));
    });
  const enterConsole = () =>
    run(async () => {
      const data = await api("console/auth/login", { method: "POST", anonymous: true, body: CONSOLE_DEMO });
      signIn(data, "console");
      navigate("/console");
    });

  return (
    <AuthCard title="Choose a role" subtitle="Greenfield Demo School · one click, no password">
      <div className="space-y-2">
        {DEMO_ROLES.map((r) => (
          <button key={r.email} disabled={busy} onClick={() => enterSchool(r.email)} className="flex w-full items-center justify-between rounded-md border border-slate-200 px-3 py-2.5 text-left hover:border-indigo-400 hover:bg-indigo-50 disabled:opacity-50">
            <span className="font-medium">{r.label}</span>
            <span className="text-xs text-slate-500">{r.hint}</span>
          </button>
        ))}
        <button disabled={busy} onClick={enterConsole} className="flex w-full items-center justify-between rounded-md border border-indigo-200 bg-indigo-50 px-3 py-2.5 text-left hover:border-indigo-400 disabled:opacity-50">
          <span className="font-medium text-indigo-800">Platform Admin</span>
          <span className="text-xs text-indigo-600">Your console</span>
        </button>
        <Alert>{error && `${error} Run "python manage.py seed_demo" if the demo school is missing.`}</Alert>
        <button className="pt-1 text-xs text-slate-500 hover:underline" onClick={onUseForm}>
          Use email and password instead
        </button>
      </div>
    </AuthCard>
  );
}

export function Login() {
  const [useForm, setUseForm] = useState(!import.meta.env.DEV);
  if (!useForm) return <DemoLogin onUseForm={() => setUseForm(true)} />;
  return <PasswordLogin />;
}

function PasswordLogin() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [choices, setChoices] = useState(null);
  const { busy, error, run } = useAction();

  const submit = (school) =>
    run(async () => {
      const data = await api("auth/login", { method: "POST", anonymous: true, body: { email, password, school: school || "" } });
      if (data.choose_school) return setChoices(data.choose_school);
      signIn(data, "school");
      navigate(homeFor({ mode: "school", user: data.user }));
    });

  return (
    <AuthCard title="Log in" subtitle="Use the email your school added for you.">
      {choices ? (
        <div className="space-y-2">
          <p className="text-sm text-slate-600">You belong to more than one school. Choose one:</p>
          {choices.map((c) => (
            <button key={c.schema} onClick={() => submit(c.schema)} className="block w-full rounded-md border border-slate-200 px-3 py-2.5 text-left text-sm hover:border-indigo-400 hover:bg-indigo-50">
              <div className="font-medium">{c.name}</div>
            </button>
          ))}
          <Alert>{error}</Alert>
          <button className="text-xs text-slate-500 hover:underline" onClick={() => setChoices(null)}>
            Back
          </button>
        </div>
      ) : (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <Field label="Email">
            <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Password">
            <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Alert>{error}</Alert>
          <Button className="w-full" disabled={busy}>
            {busy ? "Logging in…" : "Log in"}
          </Button>
          <div className="flex justify-between text-xs text-slate-500">
            <Link to="/forgot" className="hover:underline">
              Forgot password?
            </Link>
            <Link to="/console/login" className="hover:underline">
              Platform console
            </Link>
          </div>
          <p className="pt-2 text-xs text-slate-400">There is no public sign-up. Ask your school to add your email.</p>
        </form>
      )}
    </AuthCard>
  );
}

export function AcceptInvite() {
  const { token } = useParams();
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [invite, setInvite] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [form, setForm] = useState({ full_name: "", password: "", confirm: "" });
  const { busy, error, setError, run } = useAction();

  useEffect(() => {
    api(`auth/invite/${token}`, { anonymous: true })
      .then((d) => {
        setInvite(d);
        setForm((f) => ({ ...f, full_name: d.full_name || "" }));
      })
      .catch((e) => setLoadError(e.message));
  }, [token]);

  const submit = (e) => {
    e.preventDefault();
    if (form.password !== form.confirm) return setError("The passwords do not match.");
    run(async () => {
      const data = await api(`auth/invite/${token}/accept`, { method: "POST", anonymous: true, body: { full_name: form.full_name, password: form.password } });
      signIn(data, "school");
      navigate(data.user.role === "OWNER" ? "/owner" : homeFor({ mode: "school", user: data.user }));
    });
  };

  if (loadError)
    return (
      <AuthCard title="Invite link">
        <Alert>{loadError}</Alert>
        <Link to="/login" className="mt-4 block text-sm text-indigo-600 hover:underline">
          Go to log in
        </Link>
      </AuthCard>
    );
  if (!invite) return <AuthCard title="Loading invite…" />;
  return (
    <AuthCard title={`Join ${invite.school}`} subtitle={`You were added as ${invite.role.toLowerCase()} with ${invite.email}.`}>
      <form className="space-y-3" onSubmit={submit}>
        <Field label="Your full name">
          <Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        </Field>
        <Field label="Choose a password" hint="At least 8 characters, not only numbers.">
          <Input type="password" autoComplete="new-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        <Field label="Repeat password">
          <Input type="password" autoComplete="new-password" required value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} />
        </Field>
        <Alert>{error}</Alert>
        <Button className="w-full" disabled={busy}>
          {busy ? "Saving…" : "Set password and continue"}
        </Button>
      </form>
    </AuthCard>
  );
}

export function ForgotPassword() {
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState("");
  const { busy, error, run } = useAction();

  return (
    <AuthCard title="Reset password" subtitle={step === 1 ? "We will email you a 6-digit code." : `Enter the code sent to ${email}.`}>
      {done ? (
        <>
          <Alert tone="ok">{done}</Alert>
          <Link to="/login" className="mt-4 block text-sm text-indigo-600 hover:underline">
            Go to log in
          </Link>
        </>
      ) : (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            run(async () => {
              if (step === 1) {
                await api("auth/password-reset/request", { method: "POST", anonymous: true, body: { email } });
                setStep(2);
              } else {
                const r = await api("auth/password-reset/confirm", { method: "POST", anonymous: true, body: { email, code, new_password: password } });
                setDone(r.detail);
              }
            });
          }}
        >
          {step === 1 ? (
            <Field label="Email">
              <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
          ) : (
            <>
              <Field label="Code">
                <Input inputMode="numeric" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value)} />
              </Field>
              <Field label="New password">
                <Input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
            </>
          )}
          <Alert>{error}</Alert>
          <Button className="w-full" disabled={busy}>
            {step === 1 ? "Send code" : "Change password"}
          </Button>
          <Link to="/login" className="block text-center text-xs text-slate-500 hover:underline">
            Back to log in
          </Link>
        </form>
      )}
    </AuthCard>
  );
}

export function ParentReply() {
  const { token } = useParams();
  const [info, setInfo] = useState(null);
  const [reason, setReason] = useState("");
  const [done, setDone] = useState("");
  const { busy, error, setError, run } = useAction();

  useEffect(() => {
    api(`reply/${token}`, { anonymous: true })
      .then((d) => {
        setInfo(d);
        setReason(d.reply || "");
      })
      .catch((e) => setError(e.message));
  }, [token, setError]);

  return (
    <AuthCard title="Absence reason" subtitle={info ? `${info.student} · ${info.date} · ${info.status.toLowerCase()}` : ""}>
      {done ? (
        <Alert tone="ok">{done}</Alert>
      ) : (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            run(async () => setDone((await api(`reply/${token}`, { method: "POST", anonymous: true, body: { reason } })).detail));
          }}
        >
          {info && (
            <Field label="Tell the school why">
              <Textarea required maxLength={255} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Fever, will return tomorrow" />
            </Field>
          )}
          <Alert>{error}</Alert>
          {info && (
            <Button className="w-full" disabled={busy}>
              Send
            </Button>
          )}
        </form>
      )}
    </AuthCard>
  );
}
