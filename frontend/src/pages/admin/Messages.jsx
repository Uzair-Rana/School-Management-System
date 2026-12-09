import { Link } from "react-router-dom";
import { rows } from "../../api";
import { Bar, Card, Chip, Locked, PageHeader, Table, dateTime, useApi } from "../../components/ui";
import { useFeature } from "../../session";

export default function Messages() {
  const [log] = useApi("messages?page_size=200");
  const [usage] = useApi("messages/usage");
  const [prefs] = useApi("alert-preferences");
  const whatsapp = useFeature("whatsapp_alerts");
  return (
    <>
      <PageHeader title="Messages" subtitle="Every WhatsApp message costs money; switch low-value alerts to free app push." />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="WhatsApp this month">
          {usage && <Bar used={usage.whatsapp_this_month} limit={usage.whatsapp_allowance} />}
          <p className="mt-2 text-xs text-slate-500">When the allowance runs out, alerts go by email instead. The Owner can buy a top-up.</p>
        </Card>
        <Card title="Channel per alert" className="lg:col-span-2" actions={<Link to="/admin/settings?tab=notifications" className="text-sm text-indigo-700 hover:underline">Change in Settings</Link>}>
          <p className="mb-2 text-xs text-slate-500">Shared with the Owner. Change it in Settings → Notifications.</p>
          {!whatsapp && <div className="mb-3"><Locked feature="whatsapp_alerts">On your plan, alerts set to WhatsApp are sent by email instead.</Locked></div>}
          <ul className="divide-y divide-slate-100 text-sm">
            {prefs && rows(prefs).map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-2 py-2">
                <span>{p.template.replace(/_/g, " ")}</span>
                <div className="flex items-center gap-3">
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{(p.channels || [p.channel]).map((c) => c.toLowerCase()).join(" + ")}</span>
                  <span className={p.enabled ? "text-xs text-emerald-700" : "text-xs text-slate-400"}>{p.enabled ? "on" : "off"}</span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <Card title="Delivery log" className="mt-4" pad={false}>
        <Table rows={log && rows(log)} columns={[
          { key: "created_at", label: "When", render: (m) => dateTime(m.created_at) },
          { key: "template", label: "Message", render: (m) => m.template.replace(/_/g, " ") },
          { key: "channel", label: "Channel" },
          { key: "to_number", label: "To" },
          { key: "status", label: "Status", render: (m) => <Chip value={m.status === "SENT" || m.status === "DELIVERED" ? "ACTIVE" : m.status === "FAILED" ? "FAILED" : "PENDING"}>{m.status.toLowerCase()}</Chip> },
          { key: "error", label: "Error" },
        ]} />
      </Card>
    </>
  );
}
