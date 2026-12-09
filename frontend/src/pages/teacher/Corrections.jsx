import { rows } from "../../api";
import { Card, Chip, PageHeader, Table, date, dateTime, useApi } from "../../components/ui";

export default function Corrections() {
  const [data] = useApi("attendance/corrections");
  return (
    <>
      <PageHeader title="My correction requests" subtitle="Changes to a closed day need the Admin's approval." />
      <Card pad={false}>
        <Table rows={data && rows(data)} columns={[
          { key: "date", label: "Day", render: (c) => date(c.date) },
          { key: "student", label: "Student" },
          { key: "section", label: "Section" },
          { key: "change", label: "Change", render: (c) => `${c.old_status.toLowerCase()} → ${c.new_status.toLowerCase()}` },
          { key: "reason", label: "Reason" },
          { key: "status", label: "Status", render: (c) => <Chip value={c.status} /> },
          { key: "requested_at", label: "Requested", render: (c) => dateTime(c.requested_at) },
        ]} />
      </Card>
    </>
  );
}
