import { LayoutGroup, motion, MotionConfig } from "motion/react";
import { useMemo, useState } from "react";
import { rankSample, SAMPLE_SKILLS } from "../data/sample";
import { JobRow } from "../shared/JobRow";
import { mergeSkills, SkillEditor } from "../shared/skills";

/** Missing skills, most often requested first. */
function topGaps(jobs: ReturnType<typeof rankSample>) {
  const n = new Map<string, number>();
  for (const j of jobs) for (const s of j.skills_missing) n.set(s, (n.get(s) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 4);
}

export function Demo() {
  const [skills, setSkills] = useState(SAMPLE_SKILLS);
  const jobs = useMemo(() => rankSample(skills), [skills]);
  const gaps = topGaps(jobs);
  return (
    <section className="demo wrap" id="demo" aria-labelledby="demo-h">
      <header className="demo-head">
        <h2 id="demo-h" className="d2">Change the skills. Watch the order change.</h2>
        <p>These six jobs and companies are made up. The scoring is the same rule the real app uses.</p>
      </header>
      <div className="demo-side">
        <SkillEditor skills={skills} onChange={setSkills} />
        {gaps.length > 0 && (
          <div className="gaps">
            <h3>Most asked for, and missing</h3>
            <ul>
              {gaps.map(([s, n]) => (
                <li key={s}>
                  <button type="button" onClick={() => setSkills(mergeSkills(skills, [s]))}>
                    <span>Add {s}</span><span className="muted">{n} {n === 1 ? "job" : "jobs"}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <button type="button" className="link" onClick={() => setSkills(SAMPLE_SKILLS)}>Start over</button>
      </div>
      <MotionConfig reducedMotion="user">
        <LayoutGroup>
          <ol className="demo-list" aria-label="Sample jobs, best match first">
            {jobs.map((j) => (
              <motion.li key={j.id} layout="position" transition={{ type: "spring", stiffness: 260, damping: 32 }}>
                <JobRow job={j} />
              </motion.li>
            ))}
          </ol>
        </LayoutGroup>
      </MotionConfig>
    </section>
  );
}
