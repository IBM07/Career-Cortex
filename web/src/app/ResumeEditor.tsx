import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { resumeUrl } from "../data/api";
import type { Block, JobSource, Resume } from "../shared/types";

const KINDS: [Block["kind"], string][] = [
  ["name", "Name"], ["headline", "Headline"], ["contact", "Contact line"], ["heading", "Section title"],
  ["entry", "Job, project or degree"], ["bullet", "Bullet point"], ["skills", "Row of skills"], ["text", "Paragraph"],
];

/** The printed pages, as pictures. */
export function Pages({ jobId, resume, rev }: { jobId: number | null; resume: Resume; rev: number | string }) {
  return (
    <div className="pages">
      {Array.from({ length: resume.printed_pages }, (_, i) => (
        <img key={i} src={`${resumeUrl(jobId)}/page-${i + 1}.png?v=${rev}`} alt={`Page ${i + 1} of ${resume.printed_pages} of your resume`} width={1190} height={1684} />
      ))}
    </div>
  );
}

export const DownloadPdf = ({ jobId, main }: { jobId: number | null; main?: boolean }) => (
  <a className={`btn ${main ? "btn-red" : "btn-quiet"}`} href={`${resumeUrl(jobId)}.pdf?download`}>Download PDF</a>
);

export function CantPrint({ letters }: { letters: string[] }) {
  return letters.length ? <p className="progress is-bad">The PDF can't show these characters: {letters.slice(0, 12).join(" ")}. Write those words in Latin letters, or send your own file.</p> : null;
}

/** A text field that is as tall as its text. */
export function Lines({ value, onChange, label, className = "" }: { value: string; onChange: (v: string) => void; label: string; className?: string }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    const fit = () => {
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight + 2}px`;
    };
    fit();
    let width = el.clientWidth;
    const watch = new ResizeObserver(() => {
      if (el.clientWidth !== width) {
        width = el.clientWidth;
        fit();
      }
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [value]);
  return <textarea ref={ref} rows={1} className={`field lines ${className}`} value={value} aria-label={label} onChange={(e) => onChange(e.target.value.replace(/\n/g, " "))} />;
}

interface Props {
  source: JobSource;
  jobId: number | null;
  resume: Resume;
  onSaved: (r: Resume) => void;
  onClose: () => void;
}

export function ResumeEditor({ source, jobId, resume, onSaved, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const [blocks, setBlocks] = useState(resume.blocks);
  const [saved, setSaved] = useState(resume);
  const [rev, setRev] = useState(() => Date.now());
  const [state, setState] = useState<{ busy: boolean; error?: string; asking?: boolean }>({ busy: false });
  const [focus, setFocus] = useState<number | null>(null);
  const dirty = blocks !== saved.blocks;

  useLayoutEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => {
    if (focus === null) return;
    list.current?.children[focus]?.querySelector("textarea")?.focus();
    setFocus(null);
  }, [focus]);

  const edit = (i: number, patch: Partial<Block>) => setBlocks(blocks.map((b, n) => (n === i ? { ...b, ...patch } : b)));
  const remove = (i: number) => {
    setBlocks(blocks.filter((_, n) => n !== i));
    setFocus(Math.max(0, i - 1));
  };
  const addBelow = (i: number) => {
    const kind = ["name", "headline", "heading", "entry"].includes(blocks[i]!.kind) ? "bullet" : blocks[i]!.kind;
    setBlocks([...blocks.slice(0, i + 1), { id: Math.max(...blocks.map((b) => b.id)) + 1, kind, text: "" }, ...blocks.slice(i + 1)]);
    setFocus(i + 1);
  };
  const save = async () => {
    setState({ busy: true });
    try {
      const next = await source.saveResume(jobId, blocks);
      setSaved(next);
      setBlocks(next.blocks);
      setRev(Date.now());
      onSaved(next);
      setState({ busy: false });
    } catch (e) {
      setState({ busy: false, error: `That wasn't saved. ${e instanceof Error ? e.message : ""}` });
    }
  };
  const close = () => (dirty ? setState({ ...state, asking: true }) : onClose());

  return (
    <dialog ref={ref} className="editor" aria-labelledby="editor-h" onCancel={(e) => { e.preventDefault(); e.stopPropagation(); close(); }}>
      <header className="editor-bar">
        <h2 id="editor-h">{jobId === null ? "Edit your resume" : "Edit the copy for this job"}</h2>
        {state.asking && dirty ? (
          <div className="editor-do" role="alert">
            <span>Close without saving?</span>
            <button type="button" className="btn btn-quiet" onClick={onClose}>Discard changes</button>
            <button type="button" className="btn btn-quiet" autoFocus onClick={() => setState({ busy: false })}>Keep editing</button>
          </div>
        ) : (
          <div className="editor-do">
            <button type="button" className="btn btn-red" disabled={!dirty || state.busy || !blocks.length} onClick={save}>{state.busy ? "Saving" : dirty ? "Save changes" : "Saved"}</button>
            <button type="button" className="btn btn-quiet" onClick={close}>Close</button>
          </div>
        )}
      </header>
      {state.error && <p className="progress is-bad editor-error" role="alert">{state.error}</p>}
      <div className="editor-in">
        <div>
          <p className="muted editor-help">Two stars make text **bold**. A link is [words](address).</p>
          <ol ref={list} className="editor-lines">
            {blocks.map((b, i) => (
              <li key={b.id} className={`line-${b.kind}`}>
                <div className="line-text">
                  {b.kind === "skills" && <Lines className="line-label" label="Name of this row" value={b.label ?? ""} onChange={(label) => edit(i, { label })} />}
                  <Lines label={KINDS.find(([k]) => k === b.kind)![1]} value={b.text} onChange={(text) => edit(i, { text })} />
                  {(b.kind === "entry" || b.right) && <Lines className="line-right" label="Dates or place" value={b.right ?? ""} onChange={(right) => edit(i, { right })} />}
                </div>
                <div className="line-do">
                  <select className="field" aria-label="Kind of line" value={b.kind} onChange={(e) => edit(i, { kind: e.target.value as Block["kind"] })}>
                    {KINDS.map(([k, name]) => <option key={k} value={k}>{name}</option>)}
                  </select>
                  <button type="button" className="link" onClick={() => addBelow(i)}>Add a line below</button>
                  <button type="button" className="link" onClick={() => remove(i)}>Remove</button>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <div className="editor-page">
          <p className="muted" role="status">{dirty ? "Save to see your changes here." : `${saved.printed_pages} ${saved.printed_pages === 1 ? "page" : "pages"}`}</p>
          <CantPrint letters={saved.missing_letters} />
          <Pages jobId={jobId} resume={saved} rev={rev} />
        </div>
      </div>
    </dialog>
  );
}
