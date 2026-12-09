import { useState } from "react";
import { post, rows } from "../../api";
import { Alert, Button, Card, Input, PageHeader, Table, useAction, useApi } from "../../components/ui";

export default function Campuses() {
  const [data, reload] = useApi("campuses");
  const [f, setF] = useState({ name: "", address: "" });
  const { error, run } = useAction();
  return (
    <>
      <PageHeader title="Campuses" subtitle="Your plan sets how many campuses you can have." />
      <Card>
        <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => (await post("campuses", f), setF({ name: "", address: "" }), reload())); }}>
          <Input placeholder="Campus name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <Input placeholder="Address" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
          <Button>Add</Button>
        </form>
        <Alert>{error}</Alert>
        <Table rows={data && rows(data)} columns={[{ key: "name", label: "Name" }, { key: "address", label: "Address" }]} />
      </Card>
    </>
  );
}
