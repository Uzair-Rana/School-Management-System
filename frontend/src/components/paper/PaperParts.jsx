import { useEffect, useRef, useState } from "react";
import { cx } from "../ui";
import { EXAM_TYPES, cleanHtml, totalMarks } from "./paper";

/** Word-like rich text box: bold, italic, underline, lists, super/subscript, right-to-left (Urdu). */
export function RichText({ value, onChange, placeholder, minHeight = 44 }) {
  const ref = useRef(null);
  const [rtl, setRtl] = useState(false);
  useEffect(() => {
    if (ref.current && ref.current.innerHTML !== (value || "")) ref.current.innerHTML = value || "";
  }, [value]);
  const cmd = (c) => (e) => {
    e.preventDefault();
    document.execCommand(c);
    onChange(cleanHtml(ref.current.innerHTML));
  };
  const B = ({ c, children, title }) => (
    <button type="button" title={title} onMouseDown={cmd(c)} className="rounded px-1.5 py-0.5 text-xs text-slate-600 hover:bg-slate-200">{children}</button>
  );
  return (
    <div className="rounded-md border border-slate-300 bg-white focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-100">
      <div className="flex flex-wrap items-center gap-0.5 border-b border-slate-100 px-1 py-0.5">
        <B c="bold" title="Bold"><b>B</b></B>
        <B c="italic" title="Italic"><i>I</i></B>
        <B c="underline" title="Underline"><u>U</u></B>
        <B c="superscript" title="Superscript">x²</B>
        <B c="subscript" title="Subscript">x₂</B>
        <B c="insertUnorderedList" title="Bullets">• List</B>
        <B c="insertOrderedList" title="Numbering">1. List</B>
        <button type="button" onMouseDown={(e) => (e.preventDefault(), setRtl(!rtl))} className={cx("ml-auto rounded px-1.5 py-0.5 text-xs", rtl ? "bg-indigo-100 text-indigo-700" : "text-slate-500 hover:bg-slate-200")} title="Right-to-left (Urdu)">اردو</button>
      </div>
      <div
        ref={ref}
        contentEditable
        suppressContentEditableWarning
        dir={rtl ? "rtl" : "ltr"}
        data-placeholder={placeholder}
        onInput={() => onChange(cleanHtml(ref.current.innerHTML))}
        onPaste={(e) => { e.preventDefault(); document.execCommand("insertText", false, e.clipboardData.getData("text/plain")); }}
        className="prose-sm px-3 py-2 text-sm outline-none empty:before:text-slate-400 empty:before:content-[attr(data-placeholder)]"
        style={{ minHeight }}
      />
    </div>
  );
}

/** A4-style paper preview (also used for printing). */
export function PaperSheet({ meta, content, schoolName, innerRef }) {
  let n = 0;
  const total = totalMarks(content) || meta.total_marks;
  return (
    <div ref={innerRef} className="mx-auto max-w-3xl bg-white p-8 font-serif text-[15px] leading-relaxed text-slate-900 shadow-sm ring-1 ring-slate-200">
      <div className="text-center">
        <div className="text-xl font-bold uppercase tracking-wide">{schoolName}</div>
        <div className="text-base font-semibold">{EXAM_TYPES[meta.exam_type]}{meta.title ? ` · ${meta.title}` : ""}</div>
      </div>
      <div className="mt-3 flex flex-wrap justify-between gap-2 text-sm">
        <span>Class: <b>{meta.section_label}</b> &nbsp; Subject: <b>{meta.subject_name}</b></span>
        <span>Total marks: <b>{total || "—"}</b></span>
      </div>
      <div className="mt-1 flex flex-wrap justify-between gap-2 border-b border-slate-400 pb-2 text-sm">
        <span>Time: {meta.duration_minutes ? `${meta.duration_minutes} minutes` : "____"} &nbsp; Date: {meta.exam_date || "____"}</span>
        <span>Name: ______________ &nbsp; Roll no: ______</span>
      </div>
      {(content.sections || []).map((s, si) => {
        const sMarks = (s.questions || []).reduce((a, q) => a + (Number(q.marks) || 0), 0);
        return (
          <div key={si} className="mt-5">
            <div className="flex justify-between font-bold"><span dangerouslySetInnerHTML={{ __html: cleanHtml(s.title) || `Section ${si + 1}` }} /><span>({sMarks} marks)</span></div>
            {s.instructions && <div className="text-sm italic" dangerouslySetInnerHTML={{ __html: cleanHtml(s.instructions) }} />}
            {(s.questions || []).map((q, qi) => {
              n += 1;
              return (
                <div key={qi} className="mt-3">
                  <div className="flex gap-2">
                    <b>Q{n}.</b>
                    <div className="flex-1" dangerouslySetInnerHTML={{ __html: cleanHtml(q.text) || "<span style='color:#999'>Question text</span>" }} />
                    <span className="whitespace-nowrap">[{q.marks || 0}]</span>
                  </div>
                  {q.type === "MCQ" && (
                    <div className="ml-8 mt-1 grid grid-cols-2 gap-x-6 gap-y-0.5 text-sm">
                      {(q.options || []).map((o, i) => <div key={i}>({"abcdefgh"[i]}) <span dangerouslySetInnerHTML={{ __html: cleanHtml(o) }} /></div>)}
                    </div>
                  )}
                  {q.type === "TRUE_FALSE" && <div className="ml-8 mt-1 text-sm">True / False</div>}
                  {(q.type === "SHORT" || q.type === "LONG") && (
                    <div className="ml-8 mt-1">{Array.from({ length: q.type === "LONG" ? 6 : 2 }).map((_, i) => <div key={i} className="h-6 border-b border-dotted border-slate-300" />)}</div>
                  )}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
