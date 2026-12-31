import { useLayoutEffect, useRef, useState } from "react";

type Kind = "circle" | "strike" | "underline";
type Pt = [number, number];

/** Smooth curve through points (Catmull-Rom to Bezier). */
function curve(p: Pt[]) {
  let d = `M${p[0]![0].toFixed(1)} ${p[0]![1].toFixed(1)}`;
  for (let i = 0; i < p.length - 1; i++) {
    const a = p[i - 1] ?? p[i]!, b = p[i]!, c = p[i + 1]!, e = p[i + 2] ?? c;
    const n = [b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (e[0] - b[0]) / 6, c[1] - (e[1] - b[1]) / 6, c[0], c[1]];
    d += `C${n.map((v) => v.toFixed(1)).join(" ")}`;
  }
  return d;
}

function stroke(kind: Kind, w: number, h: number, seed: number) {
  const wob = (i: number) => Math.sin(seed * 12.9898 + i * 4.1414);
  if (kind === "circle") {
    const rx = w / 2 + Math.min(9, 5 + w * 0.03), ry = h / 2 + 3;
    const start = Math.PI * (1.18 + wob(1) * 0.08), n = 14;
    return curve(
      Array.from({ length: n + 1 }, (_, i): Pt => {
        const t = i / n, ang = start + t * Math.PI * 2.14;
        const r = 0.95 + t * 0.11 + wob(i) * 0.018;
        return [w / 2 + Math.cos(ang) * rx * r, h / 2 + Math.sin(ang) * ry * r];
      }),
    );
  }
  const y = kind === "strike" ? h * 0.54 : h + 1;
  const tilt = kind === "strike" ? h * 0.12 : 1.5;
  return curve(
    Array.from({ length: 5 }, (_, i): Pt => {
      const t = i / 4;
      return [-5 + t * (w + 10), y + tilt * (0.5 - t) + wob(i) * Math.min(1.8, h * 0.05)];
    }),
  );
}

/**
 * A red-pen stroke drawn around, through or under its positioned parent.
 * Decorative: the parent must carry the meaning in text.
 * `manual` leaves the drawing to a timeline that animates --drawn from 0 to 1.
 */
export function Pen({ kind, seed = 1, delay = 0, manual = false }: { kind: Kind; seed?: number; delay?: number; manual?: boolean }) {
  const ref = useRef<SVGSVGElement>(null);
  const [d, setD] = useState("");
  useLayoutEffect(() => {
    const el = ref.current!.parentElement!;
    const measure = () => setD(stroke(kind, el.offsetWidth, el.offsetHeight, seed));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [kind, seed]);
  return (
    <svg ref={ref} className={`pen ${manual ? "pen-manual" : "pen-auto"}`} style={{ animationDelay: `${delay}ms` }} aria-hidden="true">
      <path d={d} pathLength={1} style={{ animationDelay: `${delay}ms` }} />
    </svg>
  );
}
