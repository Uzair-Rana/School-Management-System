import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { patch, post } from "../api";
import { Alert, Button, Card, Field, Input, PageHeader, useAction } from "../components/ui";
import { useSession } from "../session";

export default function Profile() {
  const { user, updateUser, signOut } = useSession();
  const navigate = useNavigate();
  const [form, setForm] = useState({ full_name: user?.full_name || "", phone: user?.phone || "", whatsapp_number: user?.whatsapp_number || "" });
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [saved, setSaved] = useState("");
  const profile = useAction();
  const password = useAction();

  return (
    <>
      <PageHeader title="My profile" subtitle={user?.email} />
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Details">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              profile.run(async () => {
                updateUser(await patch("me", form));
                setSaved("Saved.");
              });
            }}
          >
            <Field label="Full name">
              <Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            </Field>
            <Field label="Phone">
              <Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </Field>
            <Field label="WhatsApp number" hint="Alerts go here, e.g. 03001234567">
              <Input value={form.whatsapp_number} onChange={(e) => setForm({ ...form, whatsapp_number: e.target.value })} />
            </Field>
            <Alert>{profile.error}</Alert>
            {saved && <Alert tone="ok">{saved}</Alert>}
            <Button disabled={profile.busy}>Save</Button>
          </form>
        </Card>
        <Card title="Change password">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              password.run(async () => {
                await post("me/password", pw);
                signOut();
                navigate("/login");
              });
            }}
          >
            <Field label="Current password">
              <Input type="password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            </Field>
            <Field label="New password" hint="You will be signed out on every device.">
              <Input type="password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
            </Field>
            <Alert>{password.error}</Alert>
            <Button disabled={password.busy}>Change password</Button>
          </form>
        </Card>
      </div>
    </>
  );
}
