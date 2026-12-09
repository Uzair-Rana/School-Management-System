import { rows } from "../api";
import { Card, Locked, PageHeader, Table, dateTime, useApi } from "../components/ui";
import { useFeature } from "../session";

export default function AuditLog() {
  const enabled = useFeature("audit_log");
  const [data] = useApi(enabled ? "audit?page_size=200" : null, [enabled]);
  if (!enabled) return (<><PageHeader title="Activity log" /><Locked feature="audit_log">See every account created, removed or changed, and who did it.</Locked></>);
  return (
    <>
      <PageHeader title="Activity log" subtitle="Every account created, removed or changed, and other important actions." />
      <Card pad={false}>
        <Table
          rows={data && rows(data)}
          columns={[
            { key: "at", label: "When", render: (r) => dateTime(r.at) },
            { key: "actor", label: "Who", render: (r) => r.actor || "System" },
            { key: "action", label: "Action", render: (r) => r.action.replace(/_/g, " ").toLowerCase() },
            { key: "target", label: "Target" },
          ]}
        />
      </Card>
    </>
  );
}
