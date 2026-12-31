import { useId, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import { Pen } from "./Pen";
import { canonical } from "./score";

export function SkillMark({ skill, have, index = 0 }: { skill: string; have: boolean; index?: number }) {
  return (
    <span className={`skill-mark ${have ? "is-have" : "is-gap"}`}>
      <span className="sr-only">{have ? "You have: " : "Missing: "}</span>
      {skill}
      <Pen kind={have ? "circle" : "strike"} seed={index + skill.length} delay={120 + index * 70} />
    </span>
  );
}

export function mergeSkills(current: string[], incoming: string[]) {
  const seen = new Set(current.map(canonical));
  const next = [...current];
  for (const raw of incoming) {
    const s = raw.trim();
    if (s && !seen.has(canonical(s))) {
      seen.add(canonical(s));
      next.push(s);
    }
  }
  return next;
}

export function SkillEditor({ skills, onChange, label = "Add a skill" }: { skills: string[]; onChange: (s: string[]) => void; label?: string }) {
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const id = useId();

  const commit = (text: string) => {
    onChange(mergeSkills(skills, text.split(/[,;\n]/)));
    setDraft("");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return;
    if ((e.key === "Enter" || e.key === ",") && draft.trim()) {
      e.preventDefault();
      commit(draft);
    } else if (e.key === "Backspace" && !draft && skills.length) {
      onChange(skills.slice(0, -1));
    }
  };
  const onPaste = (e: ClipboardEvent<HTMLInputElement>) => {
    const text = e.clipboardData.getData("text");
    if (/[,;\n]/.test(text)) {
      e.preventDefault();
      commit(draft + text);
    }
  };

  return (
    <div className="skill-editor">
      {skills.length > 0 && (
        <ul className="skill-list" aria-label="Your skills">
          {skills.map((s) => (
            <li key={s.toLowerCase()}>
              <button
                type="button"
                className="skill-chip"
                aria-label={`Remove ${s}`}
                onClick={() => {
                  onChange(skills.filter((x) => x !== s));
                  input.current?.focus({ preventScroll: true });
                }}
              >
                {s}
                <span aria-hidden="true" className="skill-x">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <label htmlFor={id} className="field-label">{label}</label>
      <div className="skill-add">
        <input
          ref={input} id={id} className="field" value={draft} autoComplete="off" spellCheck={false}
          placeholder="Python, SQL, Docker"
          onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} onPaste={onPaste}
        />
        <button type="button" className="btn btn-quiet" disabled={!draft.trim()} onClick={() => commit(draft)}>Add</button>
      </div>
    </div>
  );
}
