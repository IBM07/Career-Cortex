import aliases from "../../../skill_aliases.json";
import implies from "../../../skill_implies.json";

/** Mirrors canonical() and score() in skills.py, using the same alias file. */
export function canonical(skill: string) {
  const key = skill.toLowerCase().trim().split(/\s+/).join(" ");
  return Object.hasOwn(aliases, key) ? aliases[key as keyof typeof aliases] : key;
}

export function score(jobSkills: string[], userSkills: string[]) {
  const known = userSkills.map(canonical);
  const mine = new Set([...known, ...known.flatMap((k) => (Object.hasOwn(implies, k) ? implies[k as keyof typeof implies] : []))]);
  const seen = new Set<string>();
  const matched: string[] = [];
  const missing: string[] = [];
  for (const skill of jobSkills) {
    const key = canonical(skill);
    if (seen.has(key)) continue;
    seen.add(key);
    (mine.has(key) ? matched : missing).push(skill);
  }
  return { value: seen.size ? Math.floor((matched.length * 100) / seen.size) : 0, matched, missing };
}
