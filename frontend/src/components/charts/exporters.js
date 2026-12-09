// Downloads for the analytics board.
// - CSV: opens in Excel and imports straight into Google Sheets (File > Import).
// - Excel workbook (.xls, SpreadsheetML 2003): one worksheet per chart, opens natively in Excel.
import { toRows } from "./charts";

function save(blob, filename) {
  const url = URL.createObjectURL(blob);
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

export function downloadCsv(ds) {
  const { header, rows } = toRows(ds);
  const esc = (v) => {
    const s = v == null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [header, ...rows].map((r) => r.map(esc).join(",")).join("\r\n");
  save(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }), `${slug(ds.title)}.csv`);
}

export function downloadPng(dataUrl, title) {
  if (!dataUrl) return;
  const a = Object.assign(document.createElement("a"), { href: dataUrl, download: `${slug(title)}.png` });
  a.click();
}

const xml = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Every chart's data in one Excel workbook, plus a KPI sheet. */
export function downloadWorkbook(datasets, kpis, agencyName, range) {
  const cell = (v) => (typeof v === "number" && Number.isFinite(v) ? `<Cell><Data ss:Type="Number">${v}</Data></Cell>` : `<Cell><Data ss:Type="String">${xml(v)}</Data></Cell>`);
  const row = (cells, style) => `<Row${style ? ` ss:StyleID="${style}"` : ""}>${cells.map(cell).join("")}</Row>`;
  const sheetName = (t, i) => xml(t.replace(/[\\/?*[\]:]/g, " ").slice(0, 28) || `Sheet ${i}`);
  const kpiRows = Object.entries(kpis).map(([k, v]) => [k.replace(/_/g, " "), v ?? ""]);
  const sheets = [
    `<Worksheet ss:Name="Summary"><Table>${row([`${agencyName} - analytics`], "h")}${row([`From ${range.from} to ${range.to}`])}${row([])}${row(["Measure", "Value"], "h")}${kpiRows.map((r) => row(r)).join("")}</Table></Worksheet>`,
    ...datasets
      .filter((d) => d.data)
      .map((d, i) => {
        const { header, rows } = toRows(d);
        return `<Worksheet ss:Name="${sheetName(d.title, i + 1)}"><Table>${row([d.title], "h")}${row([])}${row(header, "h")}${rows.map((r) => row(r)).join("")}</Table></Worksheet>`;
      }),
  ];
  const doc = `<?xml version="1.0"?><?mso-application progid="Excel.Sheet"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
<Styles><Style ss:ID="h"><Font ss:Bold="1"/></Style></Styles>${sheets.join("")}</Workbook>`;
  save(new Blob([doc], { type: "application/vnd.ms-excel" }), `${slug(agencyName)}-analytics-${range.from}-to-${range.to}.xls`);
}
