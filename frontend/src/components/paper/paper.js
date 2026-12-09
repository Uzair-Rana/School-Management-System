// Exam paper helpers: question types, safe HTML, Word (.docx) export and print / PDF.
import { AlignmentType, BorderStyle, Document, HeadingLevel, Packer, Paragraph, TabStopPosition, TabStopType, TextRun } from "docx";

export const QUESTION_TYPES = {
  MCQ: "Multiple choice",
  TRUE_FALSE: "True / False",
  FILL: "Fill in the blank",
  SHORT: "Short answer",
  LONG: "Long answer",
};
export const EXAM_TYPES = { QUIZ: "Quiz", MONTHLY: "Monthly test", MID_TERM: "Mid-term", FINAL: "Final term", OTHER: "Other" };

const ALLOWED = new Set(["B", "STRONG", "I", "EM", "U", "SUP", "SUB", "BR", "P", "DIV", "UL", "OL", "LI", "SPAN"]);

/** Keep only simple formatting (the server cleans again). */
export function cleanHtml(html) {
  const doc = new DOMParser().parseFromString(`<div>${html || ""}</div>`, "text/html");
  const walk = (node) => {
    [...node.childNodes].forEach((c) => {
      if (c.nodeType === 1) {
        if (!ALLOWED.has(c.tagName)) {
          if (["SCRIPT", "STYLE", "IFRAME", "OBJECT"].includes(c.tagName)) c.remove();
          else { walk(c); c.replaceWith(...c.childNodes); }
          return;
        }
        [...c.attributes].forEach((a) => c.removeAttribute(a.name));
        walk(c);
      }
    });
  };
  walk(doc.body.firstChild);
  return doc.body.firstChild.innerHTML;
}

export const totalMarks = (content) =>
  (content?.sections || []).reduce((t, s) => t + (s.questions || []).reduce((a, q) => a + (Number(q.marks) || 0), 0), 0);

// ---------------------------------------------------------------- Word export
function runsFromHtml(html, base = {}) {
  const doc = new DOMParser().parseFromString(`<div>${html || ""}</div>`, "text/html");
  const runs = [];
  const walk = (node, style) => {
    node.childNodes.forEach((c) => {
      if (c.nodeType === 3) {
        if (c.textContent) runs.push(new TextRun({ text: c.textContent, ...style }));
      } else if (c.nodeType === 1) {
        const t = c.tagName;
        if (t === "BR") return runs.push(new TextRun({ text: "", break: 1 }));
        const s = { ...style };
        if (t === "B" || t === "STRONG") s.bold = true;
        if (t === "I" || t === "EM") s.italics = true;
        if (t === "U") s.underline = {};
        if (t === "SUP") s.superScript = true;
        if (t === "SUB") s.subScript = true;
        if ((t === "P" || t === "DIV" || t === "LI") && runs.length) runs.push(new TextRun({ text: "", break: 1 }));
        if (t === "LI") runs.push(new TextRun({ text: "• ", ...s }));
        walk(c, s);
      }
    });
  };
  walk(doc.body.firstChild, base);
  return runs;
}

export async function downloadWord(meta, content, schoolName) {
  const children = [
    new Paragraph({ alignment: AlignmentType.CENTER, heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: schoolName || "", bold: true, size: 32 })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: `${EXAM_TYPES[meta.exam_type] || ""}${meta.title ? ` · ${meta.title}` : ""}`, bold: true, size: 26 })] }),
    new Paragraph({
      tabStops: [{ type: TabStopType.RIGHT, position: TabStopPosition.MAX }],
      children: [new TextRun({ text: `Class: ${meta.section_label || ""}    Subject: ${meta.subject_name || ""}` }), new TextRun({ text: `\tTotal marks: ${totalMarks(content) || meta.total_marks || ""}` })],
    }),
    new Paragraph({
      tabStops: [{ type: TabStopType.RIGHT, position: TabStopPosition.MAX }],
      border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: "999999", space: 4 } },
      children: [new TextRun({ text: `Time: ${meta.duration_minutes ? `${meta.duration_minutes} minutes` : "____"}    Date: ${meta.exam_date || "____"}` }), new TextRun({ text: "\tName: ______________  Roll no: ______" })],
    }),
  ];
  let n = 0;
  for (const s of content.sections || []) {
    const sMarks = (s.questions || []).reduce((a, q) => a + (Number(q.marks) || 0), 0);
    children.push(new Paragraph({ spacing: { before: 240 }, tabStops: [{ type: TabStopType.RIGHT, position: TabStopPosition.MAX }], children: [...runsFromHtml(s.title, { bold: true, size: 26 }), new TextRun({ text: `\t(${sMarks} marks)`, bold: true })] }));
    if (s.instructions) children.push(new Paragraph({ children: runsFromHtml(s.instructions, { italics: true }) }));
    for (const q of s.questions || []) {
      n += 1;
      children.push(new Paragraph({ spacing: { before: 120 }, tabStops: [{ type: TabStopType.RIGHT, position: TabStopPosition.MAX }], children: [new TextRun({ text: `Q${n}. `, bold: true }), ...runsFromHtml(q.text), new TextRun({ text: `\t[${q.marks || 0}]` })] }));
      if (q.type === "MCQ") (q.options || []).forEach((o, i) => children.push(new Paragraph({ indent: { left: 720 }, children: [new TextRun({ text: `(${"abcdefgh"[i]}) ` }), ...runsFromHtml(o)] })));
      if (q.type === "TRUE_FALSE") children.push(new Paragraph({ indent: { left: 720 }, children: [new TextRun({ text: "True  /  False" })] }));
      const lines = q.type === "LONG" ? 8 : q.type === "SHORT" ? 3 : 0;
      for (let i = 0; i < lines; i++) children.push(new Paragraph({ children: [new TextRun({ text: "_".repeat(90), color: "BBBBBB" })] }));
    }
  }
  const doc = new Document({ sections: [{ properties: {}, children }] });
  const blob = await Packer.toBlob(doc);
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${(meta.subject_name || "paper").replace(/\W+/g, "-")}-${meta.section_label || ""}.docx` });
  a.click();
}

// ---------------------------------------------------------------- print / PDF
export function printHtml(innerHtml, { title = "Exam paper", watermark = "" } = {}) {
  const w = window.open("", "_blank");
  if (!w) return alert("Allow pop-ups to print.");
  w.document.write(`<!doctype html><html><head><title>${title}</title><style>
    @page { size: A4; margin: 16mm; }
    body { font-family: "Times New Roman", serif; color: #111; font-size: 12pt; }
    .wm { position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; pointer-events: none;
          font: 700 28pt sans-serif; color: rgba(0,0,0,.08); transform: rotate(-30deg); white-space: nowrap; }
    img { max-width: 100%; page-break-inside: avoid; display: block; margin: 0 auto 8mm; }
    .page-break { page-break-after: always; }
  </style></head><body>${watermark ? `<div class="wm">${watermark}</div>` : ""}${innerHtml}</body></html>`);
  w.document.close();
  w.onload = () => { w.focus(); w.print(); };
  setTimeout(() => { try { w.focus(); w.print(); } catch { /* already printing */ } }, 800);
}

/** Shrink big camera photos before upload (keeps text sharp, saves data). */
export async function compressImage(file, maxSide = 2200, quality = 0.85) {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size < 600 * 1024) return file;
  const bmp = await createImageBitmap(file).catch(() => null);
  if (!bmp) return file;
  const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(bmp.width * scale), height: Math.round(bmp.height * scale) });
  canvas.getContext("2d").drawImage(bmp, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", quality));
  return blob ? new File([blob], file.name.replace(/\.\w+$/, ".jpg"), { type: "image/jpeg" }) : file;
}
