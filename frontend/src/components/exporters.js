// Small helpers to print a table or download it as CSV (opens in Excel / Google Sheets).

const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** rows: array of arrays (first row = header). Cells may contain "\n" for line breaks. */
export function downloadCsv(filename, rows) {
  const csv = rows.map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function printTable(title, subtitle, rows) {
  const [head, ...body] = rows;
  const w = window.open("", "_blank");
  if (!w) return;
  w.document.write(`<!doctype html><html><head><title>${esc(title)}</title><style>
    body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:24px;color:#0f172a}
    h1{font-size:18px;margin:0}p{margin:4px 0 14px;color:#475569;font-size:12px}
    table{border-collapse:collapse;width:100%;font-size:11px}
    th,td{border:1px solid #cbd5e1;padding:6px;vertical-align:top;text-align:left}
    th{background:#f1f5f9}td:first-child{white-space:nowrap;font-weight:600}
    .muted{color:#94a3b8}@page{size:landscape;margin:12mm}
  </style></head><body><h1>${esc(title)}</h1><p>${esc(subtitle)}</p><table><thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>
  ${body.map((r) => `<tr>${r.map((c) => `<td>${c ? esc(c).replace(/\n/g, "<br>") : '<span class="muted">—</span>'}</td>`).join("")}</tr>`).join("")}
  </tbody></table><script>window.onload=()=>{window.print();}</script></body></html>`);
  w.document.close();
}
