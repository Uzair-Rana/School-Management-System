import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { homeFor } from "../components/Shell";
import { Alert, Button, Field, Input, Textarea, useAction } from "../components/ui";
import { useSession } from "../session";
import Icon from "../components/icons";
import { ChalkDoodles, Crest, SchoolScene } from "../components/visuals";

const FEATURES = [
  ["check", "Attendance in a tap", "Teachers, biometric devices, or both."],
  ["coins", "Fees without the paperwork", "Vouchers, receipts and dues, tracked."],
  ["family", "Parents stay in the loop", "Notices, timetables and absence replies."],
];

/** Split sign-in screen: chalkboard with the schoolhouse on the left, the form on paper on the right. */
export function AuthLayout({ children, brand = "School ERP", tagline }) {
  return (
    <div className="flex min-h-screen">
      <aside className="chalkboard sticky top-0 relative hidden h-screen w-[46%] max-w-2xl flex-col overflow-hidden text-chalk-100 lg:flex">
        <ChalkDoodles />
        <div className="relative flex shrink-0 items-center gap-3 px-10 pt-8">
          <Crest name={brand} className="h-12 w-12 drop-shadow" />
          <div>
            <div className="font-display text-xl font-semibold text-[#fbf7ec]">{brand}</div>
            <div className="font-hand text-lg leading-none text-pencil-300">{tagline || "school management, made simple"}</div>
          </div>
        </div>
        <div className="relative shrink-0 px-10 pt-[6vh]">
          <h2 className="font-display text-3xl font-semibold leading-tight text-[#fbf7ec] xl:text-[2.6rem]">
            Every class, every register, <span className="text-pencil-300">every fee</span>, in one place.
          </h2>
          <ul className="mt-6 space-y-3.5 [@media(max-height:640px)]:hidden">
            {FEATURES.map(([icon, title, hint]) => (
              <li key={title} className="flex items-start gap-3">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/10 text-pencil-200 ring-1 ring-white/15"><Icon name={icon} /></span>
                <span>
                  <span className="block font-semibold text-white">{title}</span>
                  <span className="block text-sm text-chalk-100/75">{hint}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
        <div className="relative flex min-h-0 flex-1 items-end justify-center pt-4">
          <SchoolScene className="h-full max-h-64 w-auto" />
        </div>
        <div className="relative h-4 bg-[#6f5236]">
          <span className="absolute -top-1.5 left-12 h-2.5 w-10 rounded-full bg-[#fbf7ec]" />
          <span className="absolute -top-1.5 left-26 h-2.5 w-6 rounded-full bg-pencil-200" />
          <span className="absolute -top-2.5 right-16 h-4 w-14 rounded-sm bg-[#5d574a]" />
        </div>
      </aside>

      <main className="flex flex-1 flex-col">
        {/* small screens: chalkboard strip with crest */}
        <div className="chalkboard relative flex items-center gap-3 overflow-hidden px-5 py-4 lg:hidden">
          <Crest name={brand} className="h-10 w-10" />
          <div>
            <div className="font-display text-lg font-semibold text-[#fbf7ec]">{brand}</div>
            <div className="font-hand text-base leading-none text-pencil-300">{tagline || "school management, made simple"}</div>
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center p-5 sm:p-10">{children}</div>
        <p className="pb-5 text-center text-xs text-slate-400">© {new Date().getFullYear()} {brand}</p>
      </main>
    </div>
  );
}

/** The form card itself: a sheet of ruled paper with a pencil-yellow tab. */
export function AuthSheet({ title, subtitle, eyebrow = "Welcome back", children }) {
  return (
    <div className="rise relative w-full max-w-md">
      <div className="absolute -top-3 left-8 z-10 rounded-md bg-pencil-300 px-3 py-1 font-hand text-lg leading-none text-chalk-900 shadow-sm">{eyebrow}</div>
      <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white p-7 pt-9 shadow-[0_20px_50px_-20px_rgba(31,28,23,0.35)] sm:p-9 sm:pt-10">
        <span className="absolute inset-y-0 left-0 w-1.5 bg-gradient-to-b from-indigo-600 via-chalk-500 to-pencil-400" />
        <h1 className="font-display text-3xl font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1.5 text-sm text-slate-500">{subtitle}</p>}
        <div className="mt-6">{children}</div>
      </div>
    </div>
  );
}

export function AuthCard({ title, subtitle, children, eyebrow }) {
  return (
    <AuthLayout>
      <AuthSheet title={title} subtitle={subtitle} eyebrow={eyebrow}>{children}</AuthSheet>
    </AuthLayout>
  );
}

// One-click demo logins. Only bundled in development (import.meta.env.DEV); a production
// build shows the normal email + password form. Accounts come from `manage.py seed_demo`.
const DEMO_PASSWORD = "Demo-2026!";
const DEMO_ROLES = [
  { label: "Owner", email: "owner@demo.pk", hint: "Billing, admins, money view", icon: "chart", tone: "bg-indigo-50 text-indigo-700" },
  { label: "Admin", email: "admin@demo.pk", hint: "Students, teachers, fees", icon: "shield", tone: "bg-chalk-50 text-chalk-600" },
  { label: "Teacher", email: "teacher@demo.pk", hint: "Mark attendance", icon: "teacher", tone: "bg-pencil-50 text-pencil-600" },
  { label: "Parent", email: "parent@demo.pk", hint: "Two children, pay fees", icon: "family", tone: "bg-brick-50 text-brick-600" },
  { label: "Student", email: "student@demo.pk", hint: "Attendance and fees", icon: "student", tone: "bg-indigo-50 text-indigo-700" },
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
    <AuthCard title="Choose a role" subtitle="Greenfield Demo School · one click, no password" eyebrow="Demo school">
      <div className="space-y-2">
        {DEMO_ROLES.map((r) => (
          <button key={r.email} disabled={busy} onClick={() => enterSchool(r.email)} className="group flex w-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-left transition hover:-translate-y-px hover:border-indigo-300 hover:shadow-sm disabled:opacity-50">
            <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg ${r.tone}`}><Icon name={r.icon} className="h-[18px] w-[18px]" /></span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-slate-800">{r.label}</span>
              <span className="block truncate text-xs text-slate-500">{r.hint}</span>
            </span>
            <Icon name="arrow" className="h-4 w-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-indigo-600" />
          </button>
        ))}
        <button disabled={busy} onClick={enterConsole} className="chalkboard group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition hover:-translate-y-px hover:shadow-md disabled:opacity-50">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-pencil-300 text-chalk-900"><Icon name="building" className="h-[18px] w-[18px]" /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold text-white">Platform Admin</span>
            <span className="block text-xs text-chalk-100/70">Your console for every school</span>
          </span>
          <Icon name="arrow" className="h-4 w-4 text-chalk-100/60 transition group-hover:translate-x-0.5" />
        </button>
        <Alert>{error && `${error} Run "python manage.py seed_demo" if the demo school is missing.`}</Alert>
        <button className="pt-2 text-xs font-medium text-indigo-700 hover:underline" onClick={onUseForm}>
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
            <button key={c.schema} onClick={() => submit(c.schema)} className="flex w-full items-center gap-3 rounded-xl border border-slate-200 px-3 py-2.5 text-left text-sm transition hover:border-indigo-300 hover:shadow-sm">
              <Crest name={c.name} className="h-8 w-8 shrink-0" />
              <span className="font-semibold">{c.name}</span>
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
          <Button className="w-full py-2.5" disabled={busy}>
            {busy ? "Logging in…" : <>Log in <Icon name="arrow" className="h-4 w-4" /></>}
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
    <AuthCard eyebrow="You're invited" title={`Join ${invite.school}`} subtitle={`You were added as ${invite.role.toLowerCase()} with ${invite.email}.`}>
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
    <AuthCard eyebrow="No worries" title="Reset password" subtitle={step === 1 ? "We will email you a 6-digit code." : `Enter the code sent to ${email}.`}>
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
    <AuthCard eyebrow="From the school" title="Absence reason" subtitle={info ? `${info.student} · ${info.date} · ${info.status.toLowerCase()}` : ""}>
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
