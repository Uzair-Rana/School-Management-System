import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api } from "../../api";
import { Alert, Button, Field, Input, useAction } from "../../components/ui";
import { useSession } from "../../session";
import { AuthCard } from "../Auth";

export default function ConsoleLogin() {
  // In development the role picker on /login has a one-click Platform Admin entry.
  if (import.meta.env.DEV) return <Navigate to="/login" replace />;
  return <ConsoleLoginForm />;
}

function ConsoleLoginForm() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();
  return (
    <AuthCard eyebrow="Team only" title="Platform console" subtitle="For you and your team only.">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            const data = await api("console/auth/login", { method: "POST", anonymous: true, body: { email, password } });
            signIn(data, "console");
            navigate("/console");
          });
        }}
      >
        <Field label="Email">
          <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Alert>{error}</Alert>
        <Button className="w-full" disabled={busy}>
          Log in
        </Button>
        <Link to="/login" className="block text-center text-xs text-slate-500 hover:underline">
          School login
        </Link>
      </form>
    </AuthCard>
  );
}
