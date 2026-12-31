import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { Pen } from "../shared/Pen";

gsap.registerPlugin(ScrollTrigger);

const M = ({ k, children, seed }: { k: "have" | "gap" | "src"; children: string; seed: number }) => (
  <span className={`m m-${k}`}>
    {k !== "src" && <span className="sr-only">{k === "have" ? "(on the resume) " : "(missing) "}</span>}
    {children}
    <Pen manual kind={k === "have" ? "circle" : k === "gap" ? "strike" : "underline"} seed={seed} />
  </span>
);
const Doc = ({ label, title, children }: { label: string; title: string; children: ReactNode }) => (
  <article className="doc">
    <p className="doc-label">{label}</p>
    <h3>{title}</h3>
    {children}
  </article>
);

/** One resume read against one posting. Scroll drives the pen; without motion it is simply already marked. */
export function Reading() {
  const root = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const mm = gsap.matchMedia(root);
    const build = (pinned: boolean) => {
      const q = gsap.utils.selector(root);
      const pens = (sel: string) => q(`${sel} .pen`);
      gsap.set(q(".m .pen"), { "--drawn": 0 });
      gsap.set(q(".sum-part"), { opacity: 0, y: 24 });
      const tl = gsap.timeline({
        defaults: { ease: "power1.inOut" },
        scrollTrigger: pinned
          ? { trigger: q(".reading-stage")[0], start: "top top", end: "+=170%", pin: true, scrub: 0.6 }
          : { trigger: q(".docs")[0], start: "top 60%", end: "bottom 55%", scrub: 0.6 },
      });
      tl.to(pens(".m-src"), { "--drawn": 1, duration: 1, stagger: 0.35 })
        .to(pens(".m-have"), { "--drawn": 1, duration: 1, stagger: 0.5 })
        .to(q(".sum-have"), { opacity: 1, y: 0, duration: 0.7 }, "<0.8")
        .to(pens(".m-gap"), { "--drawn": 1, duration: 0.8, stagger: 0.5 })
        .to(q(".sum-total"), { opacity: 1, y: 0, duration: 0.7 }, "<0.4")
        .to(q(".sum-result"), { opacity: 1, y: 0, duration: 0.8 })
        .to({}, { duration: 0.8 });
    };
    mm.add("(prefers-reduced-motion: no-preference) and (min-width: 60.01rem) and (min-height: 42rem)", () => build(true));
    mm.add("(prefers-reduced-motion: no-preference) and (max-width: 60rem), (prefers-reduced-motion: no-preference) and (max-height: 41.99rem)", () => build(false));
    // Text reflows once the fonts arrive, which moves every trigger.
    let live = true;
    document.fonts.ready.then(() => live && ScrollTrigger.refresh());
    return () => {
      live = false;
      mm.revert();
    };
  }, []);

  return (
    <section ref={root} className="reading" aria-labelledby="reading-h">
      <div className="reading-stage wrap">
        <h2 id="reading-h" className="d2">It reads both sides, then does the sum.</h2>
        <div className="docs">
          <Doc label="Your resume" title="Experience">
            <p>Built the returns service in <M k="src" seed={2}>Python</M> and <M k="src" seed={5}>Flask</M>, handling every refund the shop issued.</p>
            <p>Moved reporting out of spreadsheets and into <M k="src" seed={3}>SQL</M>.</p>
            <p>Packaged all of it with <M k="src" seed={7}>Docker</M> so anyone on the team could run it.</p>
          </Doc>
          <Doc label="The posting" title="What we're looking for">
            <p>You'll own a <M k="have" seed={4}>Python</M> and <M k="have" seed={9}>Flask</M> service backed by <M k="have" seed={6}>SQL</M>.</p>
            <p>We ship in <M k="have" seed={8}>Docker</M>, and cache with <M k="gap" seed={2}>Redis</M> when it gets busy.</p>
            <p>Bonus if you've run <M k="gap" seed={5}>Kubernetes</M> before.</p>
          </Doc>
        </div>
        <p className="sum">
          <span className="sum-part sum-have"><b>4</b> you have</span>
          <span className="sum-part sum-total"><i aria-hidden="true">/</i><span className="sr-only">out of </span><b>6</b> they ask for</span>
          <span className="sum-part sum-result"><i aria-hidden="true">=</i><span className="sr-only">equals </span><b>66%</b> match</span>
        </p>
      </div>
    </section>
  );
}
