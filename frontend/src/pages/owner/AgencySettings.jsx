import { useEffect, useState } from "react";
import { patch } from "../../api";
import { Alert, Button, Card, Field, Input, Locked, PageHeader, useAction, useApi } from "../../components/ui";
import { useFeature, useSession } from "../../session";

export default function AgencySettings({ embedded = false }) {
  const { reloadSchool } = useSession();
  const canBrand = useFeature("custom_branding");
  const [agency, reload] = useApi("agency");
  const [f, setF] = useState(null);
  const [slug, setSlug] = useState("");
  const [ok, setOk] = useState("");
  const [copied, setCopied] = useState(false);
  const details = useAction();
  const url = useAction();

  useEffect(() => {
    if (agency?.name) {
      setF({ name: agency.name, city: agency.city || "", owner_phone: agency.owner_phone || "" });
      setSlug(agency.slug || "");
    }
  }, [agency]);
  if (!f) return <PageHeader title="Agency settings" subtitle="Loading…" />;

  const saved = (msg) => (setOk(msg), reload(), reloadSchool());
  return (
    <>
      {!embedded && <PageHeader title="Agency settings" subtitle="Your agency's name appears to every teacher, parent and student, and in the platform's console." />}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Agency details">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); details.run(async () => (await patch("agency", f), saved("Agency details saved."))); }}>
            <Field label="Agency name" hint="e.g. Al-Huda Academy, Greenfield School"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <Field label="City"><Input value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} /></Field>
            <Field label="Contact phone"><Input value={f.owner_phone} onChange={(e) => setF({ ...f, owner_phone: e.target.value })} /></Field>
            <Alert>{details.error}</Alert>
            <Button disabled={details.busy}>Save</Button>
          </form>
        </Card>
        <Card title="Your agency's address">
          <p className="text-sm text-slate-600">Share this link with your staff and parents. It opens your agency's own login page.</p>
          <div className="mt-2 flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
            <code className="flex-1 truncate text-sm text-indigo-700">{agency.url}</code>
            <Button size="sm" variant="secondary" onClick={() => (navigator.clipboard?.writeText(agency.url), setCopied(true), setTimeout(() => setCopied(false), 1500))}>{copied ? "Copied" : "Copy"}</Button>
          </div>
          <div className="mt-4">
            {canBrand ? (
              <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); url.run(async () => (await patch("agency", { slug }), saved("Address changed. The old link no longer works."))); }}>
                <Field label="URL name" hint="Letters, digits and hyphens. Changing it breaks the old link.">
                  <Input value={slug} onChange={(e) => setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""))} />
                </Field>
                <Alert>{url.error}</Alert>
                <Button variant="secondary" disabled={url.busy || slug === agency.slug}>Change address</Button>
              </form>
            ) : (
              <Locked feature="custom_branding">Choose your own address (for example /a/al-huda-academy) on a plan with Custom agency URL.</Locked>
            )}
          </div>
        </Card>
      </div>
      {ok && <div className="mt-4"><Alert tone="ok">{ok}</Alert></div>}
    </>
  );
}
