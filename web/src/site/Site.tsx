import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { useEffect } from "react";
import { CopyButton } from "../shared/CopyButton";
import { SkillMark } from "../shared/skills";
import { Demo } from "./Demo";
import { Reading } from "./Reading";

const REPO = "https://github.com/IBM07/Career-Cortex";

function useSmoothScroll() {
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const lenis = new Lenis({ anchors: true });
    const tick = (t: number) => lenis.raf(t * 1000);
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, []);
}

function Hero() {
  return (
    <section className="hero wrap" aria-labelledby="hero-h">
      <div className="hero-copy">
        <h1 id="hero-h" className="d1">
          {["Your resume,", "marked up", "against", "real jobs."].map((l, i) => (
            <span className="line" key={l}><span style={{ animationDelay: `${i * 80}ms` }}>{l} </span></span>
          ))}
        </h1>
        <p className="hero-sub">Career Cortex scores job postings against your resume and shows the skills you're missing. It runs on your own computer, so your resume stays there.</p>
        <div className="hero-act">
          <a className="btn btn-red" href="#install">Run it yourself</a>
          <a className="link" href="#demo">Try the demo</a>
        </div>
      </div>
      <figure className="hero-doc">
        <figcaption>Backend Engineer, Bookings <span>Sample posting</span></figcaption>
        <ul>
          {(["Python", "Flask", "SQL", "Docker", "Redis"] as const).map((s, i) => (
            <li key={s}><SkillMark skill={s} have={s !== "Redis"} index={i + 7} /></li>
          ))}
        </ul>
        <p className="hero-score"><b>80%</b><span>4 of 5 skills</span></p>
      </figure>
    </section>
  );
}

const STAGES = [
  { name: "Collect", file: "company_feeds.py", text: "Give it a job title. It reads the public job pages of over 100 companies and two remote job sites, Himalayas and Jobicy, and saves what fits to a file on your computer. Y Combinator and Wellfound are optional extras." },
  { name: "Read", file: "extractor.py", text: "A language model running in Ollama picks out the skills each posting asks for. No Ollama? Simple keyword matching does the job, less accurately." },
  { name: "Compare", file: "skills.py", text: "Your skills are checked against each job's list. The score is the share you have. Jobs that want far more experience, or aren't open to your country, are left out." },
];

function How() {
  return (
    <section className="how wrap" aria-labelledby="how-h">
      <h2 id="how-h" className="d2">Three programs, one computer.</h2>
      <ol>
        {STAGES.map((s) => (
          <li key={s.name}>
            <h3>{s.name}</h3>
            <p>{s.text}</p>
            <a className="mono" href={`${REPO}/blob/main/${s.file}`}>{s.file}</a>
          </li>
        ))}
      </ol>
      <p className="how-private">There's no account and no hosted version. Your resume is read and kept on your machine, it's never uploaded, and you can delete it any time. An optional Chrome extension fills in application forms with your details. You check each one and press Submit yourself. The two job sites are sent the job title, country and experience level you search for. Companies are only asked for their job lists, some of them by country.</p>
    </section>
  );
}

const STEPS: { title: string; note?: string; cmd: string }[] = [
  { title: "Get the code", cmd: "git clone https://github.com/IBM07/Career-Cortex.git\ncd Career-Cortex\npip install -r requirements.txt" },
  { title: "Start it", cmd: "python api.py", note: "Open http://127.0.0.1:5000 and hand over your resume. There's no database to set up." },
  { title: "Add Ollama for better reading", cmd: "ollama pull qwen3.5:4b-q4_K_M", note: "Optional, and 3.3 GB. With an 8 GB graphics card, the larger qwen3.5:9b-q4_K_M finds more. Set OLLAMA_MODEL in a .env file to use it." },
];

function Install() {
  return (
    <section className="install wrap" id="install" aria-labelledby="install-h">
      <header>
        <h2 id="install-h" className="d2">Run it yourself.</h2>
        <p>You'll need Python 3.10 or newer. Ollama is optional.</p>
        <a className="btn btn-red" href={REPO}>View on GitHub</a>
      </header>
      <ol>
        {STEPS.map((s) => (
          <li key={s.title}>
            <div className="step-head"><h3>{s.title}</h3><CopyButton text={s.cmd} label="Copy" className="link" /></div>
            <pre className="mono" tabIndex={0} aria-label={`Commands: ${s.title}`}>{s.cmd}</pre>
            {s.note && <p>{s.note}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Site() {
  useSmoothScroll();
  return (
    <>
      <header className="top wrap">
        <span className="wordmark">Career Cortex</span>
        <nav aria-label="Main"><a href="#demo">Demo</a><a href="#install">Install</a><a href={REPO}>GitHub</a></nav>
      </header>
      <main>
        <Hero />
        <Reading />
        <Demo />
        <How />
        <Install />
      </main>
      <footer className="foot wrap">
        <p className="foot-line"><span>Built by <a href="https://github.com/IBM07">Ibrahim</a></span><a href={`${REPO}/issues`}>Report a problem</a></p>
        <p className="foot-mark" aria-hidden="true">Career Cortex</p>
      </footer>
    </>
  );
}
