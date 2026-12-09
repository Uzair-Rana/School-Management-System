import { useState } from "react";
import { del, patch, post, rows } from "../../api";
import { themeFor } from "../../components/PlanCards";
import { Alert, Button, Card, Field, Input, Modal, PageHeader, Select, Table, cx, money, useAction, useApi } from "../../components/ui";

const COLORS = ["slate", "silver", "gold", "diamond", "indigo", "emerald", "rose"];

export default function Plans() {
  const [data, reload] = useApi("console/plans");
  const [catalog] = useApi("console/feature-catalog");
  const [edit, setEdit] = useState(null);
  const { busy, error, run } = useAction();
  const cat = catalog || [];
  const plans = data ? rows(data) : null;
  const blank = { name: "", code: "", tagline: "", color: "indigo", is_featured: false, monthly_price: "", yearly_price: "", currency: "PKR", is_public: true, sort_order: (plans?.length || 0) + 1, features: {} };
  const save = () =>
    run(async () => {
      if (edit.id) await patch(`console/plans/${edit.id}`, edit);
      else await post("console/plans", edit);
      setEdit(null);
      reload();
    });

  return (
    <>
      <PageHeader title="Plans & pricing" subtitle="Subscription packages Owners see as cards. Changes reach every agency within seconds; price changes are kept in history." actions={<Button onClick={() => setEdit(blank)}>New package</Button>} />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {(plans || []).filter((p) => !p.is_retired).map((p) => {
          const t = themeFor(p.color);
          return (
            <button key={p.id} onClick={() => setEdit({ ...p, features: { ...p.feature_map } })} className="overflow-hidden rounded-xl border border-slate-200 bg-white text-left shadow-sm hover:border-indigo-300">
              <div className={cx("bg-gradient-to-br px-4 py-3 text-white", t.head)}>
                <div className="flex items-center justify-between font-bold">
                  <span>{t.icon} {p.name}</span>
                  {p.is_featured && <span className="rounded-full bg-white/90 px-2 text-[10px] uppercase text-amber-700">Popular</span>}
                </div>
                <div className="text-xl font-extrabold">{money(p.monthly_price, p.currency)}<span className="text-xs font-normal">/mo</span></div>
              </div>
              <div className="px-4 py-2 text-xs text-slate-500">{p.tagline || "No tagline"} · {p.schools} agencies{!p.is_public && " · hidden"}</div>
            </button>
          );
        })}
      </div>

      <Card pad={false}>
        <Table
          rows={plans}
          onRow={(p) => setEdit({ ...p, features: { ...p.feature_map } })}
          columns={[
            { key: "name", label: "Package", render: (p) => <span className="font-medium">{p.name}{p.is_retired && " (retired)"}{!p.is_public && !p.is_retired && " (hidden)"}</span> },
            { key: "monthly_price", label: "Monthly", render: (p) => money(p.monthly_price, p.currency) },
            { key: "yearly_price", label: "Yearly", render: (p) => money(p.yearly_price, p.currency) },
            { key: "students", label: "Students", render: (p) => p.feature_map.max_students ?? "Unlimited" },
            { key: "feats", label: "Features on", render: (p) => `${cat.filter((f) => f.kind === "feature" && p.feature_map[f.key]).length} / ${cat.filter((f) => f.kind === "feature").length}` },
            { key: "schools", label: "Agencies" },
          ]}
        />
      </Card>
      <Coupons />

      <Modal open={!!edit} wide title={edit?.id ? `Edit ${edit.name}` : "New package"} onClose={() => setEdit(null)} footer={<>
        {edit?.id && <Button variant="secondary" onClick={() => run(async () => (await del(`console/plans/${edit.id}`), setEdit(null), reload()))}>Retire / delete</Button>}
        <Button disabled={busy} onClick={save}>Save</Button>
      </>}>
        {edit && (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Name"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value, code: edit.id ? edit.code : e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, "-") })} /></Field>
              <Field label="Code"><Input value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
              <Field label="Card colour"><Select value={edit.color} onChange={(e) => setEdit({ ...edit, color: e.target.value })} options={COLORS.map((c) => ({ value: c, label: c }))} /></Field>
              <Field label="Tagline" className="sm:col-span-3"><Input value={edit.tagline} onChange={(e) => setEdit({ ...edit, tagline: e.target.value })} placeholder="e.g. Online fees, analytics and your own agency URL" /></Field>
              <Field label="Monthly price"><Input type="number" value={edit.monthly_price} onChange={(e) => setEdit({ ...edit, monthly_price: e.target.value, yearly_price: edit.id ? edit.yearly_price : Math.round(Number(e.target.value) * 12 * 0.8) })} /></Field>
              <Field label="Yearly price" hint="Default: 12 months less 20%"><Input type="number" value={edit.yearly_price} onChange={(e) => setEdit({ ...edit, yearly_price: e.target.value })} /></Field>
              <Field label="Order on cards"><Input type="number" value={edit.sort_order} onChange={(e) => setEdit({ ...edit, sort_order: Number(e.target.value) })} /></Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_public} onChange={(e) => setEdit({ ...edit, is_public: e.target.checked })} /> Shown to Owners</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_featured} onChange={(e) => setEdit({ ...edit, is_featured: e.target.checked })} /> “Most popular” ribbon</label>
            </div>
            <div>
              <h4 className="mb-2 text-sm font-semibold">Limits</h4>
              <div className="grid gap-3 sm:grid-cols-3">
                {cat.filter((f) => f.kind === "limit").map((f) => (
                  <Field key={f.key} label={f.label} hint="Empty = unlimited">
                    <Input type="number" value={edit.features[f.key] ?? ""} onChange={(e) => setEdit({ ...edit, features: { ...edit.features, [f.key]: e.target.value === "" ? null : Number(e.target.value) } })} />
                  </Field>
                ))}
              </div>
            </div>
            <div>
              <h4 className="mb-2 text-sm font-semibold">Features</h4>
              <div className="grid gap-2 sm:grid-cols-2">
                {cat.filter((f) => f.kind === "feature").map((f) => (
                  <label key={f.key} className="flex items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-0.5" checked={!!edit.features[f.key]} onChange={(e) => setEdit({ ...edit, features: { ...edit.features, [f.key]: e.target.checked } })} />
                    <span>{f.label}{f.status === "soon" && <span className="ml-1 text-xs text-slate-400">(coming soon)</span>}{f.help && <span className="block text-xs text-slate-500">{f.help}</span>}</span>
                  </label>
                ))}
              </div>
            </div>
            <Alert>{error}</Alert>
          </div>
        )}
      </Modal>
    </>
  );
}

function Coupons() {
  const [data, reload] = useApi("console/coupons");
  const [f, setF] = useState({ code: "", percent_off: "", amount_off: "", valid_until: "", max_uses: "" });
  const { error, run } = useAction();
  return (
    <Card title="Coupons" className="mt-4">
      <form className="mb-3 grid gap-2 sm:grid-cols-6" onSubmit={(e) => { e.preventDefault(); run(async () => { await post("console/coupons", Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === "" ? null : v]))); setF({ code: "", percent_off: "", amount_off: "", valid_until: "", max_uses: "" }); reload(); }); }}>
        <Input placeholder="CODE" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} />
        <Input placeholder="% off" type="number" value={f.percent_off} onChange={(e) => setF({ ...f, percent_off: e.target.value })} />
        <Input placeholder="Amount off" type="number" value={f.amount_off} onChange={(e) => setF({ ...f, amount_off: e.target.value })} />
        <Input type="date" value={f.valid_until} onChange={(e) => setF({ ...f, valid_until: e.target.value })} />
        <Input placeholder="Max uses" type="number" value={f.max_uses} onChange={(e) => setF({ ...f, max_uses: e.target.value })} />
        <Button>Add coupon</Button>
      </form>
      <Alert>{error}</Alert>
      <Table rows={data && rows(data)} columns={[
        { key: "code", label: "Code" },
        { key: "off", label: "Discount", render: (c) => (c.percent_off ? `${c.percent_off}%` : money(c.amount_off)) },
        { key: "valid_until", label: "Valid until" },
        { key: "uses", label: "Used", render: (c) => `${c.times_used} / ${c.max_uses ?? "∞"}` },
        { key: "x", label: "", render: (c) => <Button size="sm" variant="ghost" onClick={() => run(async () => (await del(`console/coupons/${c.id}`), reload()))}>Delete</Button> },
      ]} />
    </Card>
  );
}
