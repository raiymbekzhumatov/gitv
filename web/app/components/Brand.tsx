import { type CSSProperties, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useLang } from "../i18n";
import "./brand.css";

// The site header: logo + wordmark, linking home. Shared by every page. On the home page (home) the wordmark is the
// page's heading, with a line saying what the site is: search engines read it as what the page is about.
// For the New Year holidays the logo wears a Santa hat and a garland hangs across the header.
export function Brand({ home = false }: { home?: boolean }) {
  const { t } = useLang();
  return (
    <header className="gitv-brand">
      <Link to="/">
        <span className="gitv-mark-wrap">
          <img src="/Logo-116.jpg" alt="" className="gitv-mark" width={58} height={58} />
          <SantaHat />
        </span>
        {home ? (
          <h1 className="gitv-brand-name">
            GITV{" "}
            <span className="gitv-brand-tagline">{t("Genshin Impact Spiral Abyss tournaments & stats", "Турниры и статистика Витой Бездны Genshin Impact")}</span>
          </h1>
        ) : (
          <span>GITV</span>
        )}
      </Link>
      <Garland />
    </header>
  );
}

// A Santa hat sitting on the logo, drawn flat in the garland's red: a cone whose tip flops over to the right, a
// scalloped brim and a pompom.
function SantaHat() {
  return (
    <svg className="gitv-santa-hat" viewBox="0 0 80 64" aria-hidden="true">
      <path d="M13 47 C15 30 25 14 41 8 C53 4 63 12 66 30 C62 26 57 22 52 22 C50 30 54 39 59 47 Z" fill="#f84b4b" />
      <path d="M52 22 C50 30 54 39 59 47 L51 47 C47 39 46 30 52 22 Z" fill="#c2303a" />
      <g fill="#f1f3f7">
        <rect x="8" y="41" width="56" height="12" rx="6" />
        {[13, 21, 29, 37, 45, 53, 60].map((x, i) => <circle key={`t${x}`} cx={x} cy={i % 2 ? 41.8 : 42.6} r={i % 2 ? 4.6 : 4.2} />)}
        {[16, 25, 34, 43, 52].map((x, i) => <circle key={`b${x}`} cx={x} cy={51.8} r={i % 2 ? 3.6 : 3.2} />)}
        <circle cx="66" cy="33" r="7.5" />
      </g>
    </svg>
  );
}

const BULB = "#ffd45c"; // warm yellow
const GAP = 76; // wanted distance between two lights, px: sparse
const TOP = 5; // height of the hooks the lights hang from
const SAG = 9; // how far the wire dips between two lights

// A string of lights across the whole header, from edge to edge, over the logo and the wordmark, after the classic
// "Pure CSS Christmas Lights" (Toby, CodePen): a thin dark wire dipping in shallow arcs between sparse lights, each
// light hanging from its hook on a small dark socket, slightly tilted this way or that, glowing softly and breathing
// slowly out of step with its neighbours. It takes no clicks: everything under it works as before. It is measured
// so the end lights sit near each edge, and drawn only once the width is known.
function Garland() {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const n = width > 120 ? Math.max(2, Math.round(width / GAP)) : 0;
  const gap = n ? width / n : 0;
  // A light in the middle of each gap-wide cell; the wire also runs out past both edges so it never just stops.
  const xs = Array.from({ length: n }, (_, i) => gap * (i + 0.5));
  const ends = [-gap / 2, ...xs, width + gap / 2];
  const d = n ? `M ${ends[0]} ${TOP} ` + ends.slice(1).map((x, i) => `Q ${(ends[i] + x) / 2} ${TOP + SAG * 2} ${x} ${TOP}`).join(" ") : "";

  return (
    <div className="gitv-garland" ref={box} aria-hidden="true">
      {n > 0 && (
        <svg width={width} height="44" viewBox={`0 0 ${width} 44`}>
          <defs>
            <filter id="bulb-glow" x="-200%" y="-200%" width="500%" height="500%">
              <feGaussianBlur stdDeviation="5" />
            </filter>
          </defs>
          <path d={d} fill="none" stroke="#465267" strokeWidth="1.8" strokeLinecap="round" />
          {xs.map((x, i) => {
            const tilt = [-9, 6, -4, 10, -7, 3][i % 6];
            const style = { "--tw": `${2.6 + ((i * 7) % 5) * 0.45}s`, "--tw-delay": `${-((i * 11) % 13) * 0.37}s` } as CSSProperties;
            return (
              <g key={i} transform={`translate(${x.toFixed(1)} ${TOP}) rotate(${tilt})`}>
                <ellipse className="gitv-bulb-glow" style={style} cx="0" cy="14" rx="9" ry="10" fill={BULB} filter="url(#bulb-glow)" />
                <rect x="-3.5" y="-1.5" width="7" height="6" rx="1.5" fill="#465267" />
                <ellipse cx="0" cy="12.5" rx="5.5" ry="7" fill={BULB} />
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}
