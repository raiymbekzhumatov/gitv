import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useLang } from "../i18n";
import { fetchEloHistory, type EloHistory, type EloPoint } from "./api";
import "./elo-chart.css";

const START = 1500; // everyone's rating before their first match (api/app/services/stats/elo.py)
const HEIGHT = 240;
const PAD = { top: 18, right: 16, bottom: 26, left: 44 };
const DAY = 86400000;
const BREAK_DAYS = 21; // a gap this long is drawn as a break: a dashed join over a shaded band
const EDGE = 0.8; // room left of the first match and right of the last, in steps
const MIN_SPAN = 8; // the closest zoom shows about this many steps across

// The x axis is not calendar time but a warped one: every match takes at least one step, and the gap before it adds
// a step that grows with the log of its length, capped. Games of one evening spread out; months away shrink to a notch.
function step(days: number) {
  return 1 + Math.min(7, 1.5 * Math.log2(1 + Math.max(0, days)));
}

// Round numbers for the y axis: a step of 10…400 giving about four lines.
function yTicks(lo: number, hi: number) {
  const step = [10, 25, 50, 100, 200, 400].find((s) => (hi - lo) / s <= 5) ?? 400;
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  return ticks;
}

function pauseLabel(days: number, t: (en: string, ru: string) => string) {
  const months = Math.round(days / 30);
  if (months >= 1) return t(`${months} mo off`, `пауза ${months} мес.`);
  const weeks = Math.round(days / 7);
  return t(`${weeks} wk off`, `пауза ${weeks} нед.`);
}

type View = [number, number];

// The player's Elo over time: one line, a dashed 1500 start, the peak marked; hover shows the match, a click opens it.
// Pinch (or Ctrl + wheel) zooms, dragging pans, the buttons zoom and reset.
export function EloChart({ playerId, stygian = false }: { playerId: string; stygian?: boolean }) {
  const { t, date, locale } = useLang();
  const navigate = useNavigate();
  const clip = useId();
  const [data, setData] = useState<EloHistory | null | undefined>(undefined);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const [view, setView] = useState<View | null>(null); // null: the whole history
  const box = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    setData(undefined);
    setView(null);
    setHover(null);
    fetchEloHistory(playerId, controller.signal, stygian).then(setData).catch(() => { if (!controller.signal.aborted) setData(null); });
    return () => controller.abort();
  }, [playerId, stygian]);

  useEffect(() => {
    if (!box.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current);
    return () => observer.disconnect();
  }, [data]);

  const points = data?.points ?? [];

  // Where each match sits on the warped axis, and the long gaps between them.
  const axis = useMemo(() => {
    const times = points.map((p) => new Date(p.date).getTime());
    const us: number[] = [];
    const breaks: { from: number; to: number; days: number }[] = [];
    times.forEach((time, i) => {
      if (!i) return void us.push(0);
      const days = (time - times[i - 1]) / DAY;
      us.push(us[i - 1] + step(days));
      if (days >= BREAK_DAYS) breaks.push({ from: i - 1, to: i, days });
    });
    const end = us.length ? us[us.length - 1] : 0;
    return { times, us, breaks, domain: [-EDGE, end + EDGE] as View };
  }, [points]);

  const full = axis.domain;
  const span = full[1] - full[0];
  const minSpan = Math.min(span, MIN_SPAN);
  const [v0, v1] = view ?? full;
  const zoomed = view != null && v1 - v0 < span - 1e-6;

  function clampView(a: number, b: number): View | null {
    let w = Math.max(minSpan, Math.min(span, b - a));
    if (w >= span - 1e-6) return null;
    const mid = (a + b) / 2;
    let lo = mid - w / 2;
    lo = Math.max(full[0], Math.min(full[1] - w, lo));
    return [lo, lo + w];
  }

  const geometry = useMemo(() => {
    if (!points.length || !width) return null;
    const plotW = Math.max(40, width - PAD.left - PAD.right), plotH = HEIGHT - PAD.top - PAD.bottom;
    const x = (u: number) => PAD.left + ((u - v0) / (v1 - v0)) * plotW;
    const xs = axis.us.map(x);
    // The y range fits what is on screen: the visible matches and the line running in from either side.
    const inView = axis.us.map((u, i) => i).filter((i) => axis.us[i] >= v0 && axis.us[i] <= v1);
    const first = inView.length ? inView[0] : axis.us.findIndex((u) => u > v1);
    const last = inView.length ? inView[inView.length - 1] : first - 1;
    const near = [first - 1, ...inView, last + 1].filter((i) => i >= 0 && i < points.length);
    const values = near.map((i) => points[i].elo);
    if (!zoomed || first <= 0) values.push(START);
    let lo = Math.min(...values), hi = Math.max(...values);
    const padV = Math.max(8, (hi - lo) * 0.08);
    lo = Math.floor((lo - padV) / 10) * 10; hi = Math.ceil((hi + padV) / 10) * 10;
    const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * plotH;
    const ys = points.map((p) => y(p.elo));

    // Solid runs between breaks; a break is crossed by a dashed join.
    const breakAt = new Set(axis.breaks.map((b) => b.to));
    let solid = "";
    points.forEach((_, i) => { solid += `${i && !breakAt.has(i) ? "L" : "M"}${xs[i].toFixed(1)},${ys[i].toFixed(1)}`; });
    const joins = axis.breaks.map((b) => `M${xs[b.from].toFixed(1)},${ys[b.from].toFixed(1)}L${xs[b.to].toFixed(1)},${ys[b.to].toFixed(1)}`).join("");

    // One label per month, at its first match, dropped where it would crowd its neighbour.
    const months: { x: number; label: string }[] = [];
    let lastMonth = "", lastYear = -1, lastX = -Infinity;
    axis.times.forEach((time, i) => {
      const d = new Date(time);
      const key = `${d.getFullYear()}-${d.getMonth()}`;
      if (key === lastMonth) return;
      lastMonth = key;
      const px = xs[i];
      if (px < PAD.left - 1 || px > PAD.left + plotW + 1 || px - lastX < 64) return;
      const label = d.getFullYear() !== lastYear
        ? d.toLocaleDateString(locale, { month: "short", year: "2-digit" })
        : d.toLocaleDateString(locale, { month: "short" });
      lastYear = d.getFullYear(); lastX = px;
      months.push({ x: px, label });
    });

    const peak = points.reduce((best, p, i) => (p.elo > points[best].elo ? i : best), 0);
    const dots = plotW / Math.max(1, inView.length) >= 9;
    return { x, xs, ys, y, solid, joins, months, peak, lo, hi, plotW, plotH, inView, dots };
  }, [points, width, axis, v0, v1, zoomed, locale]);

  // Ctrl + wheel and trackpad pinch zoom about the cursor; a sideways swipe pans. A plain wheel scrolls the page.
  const viewRef = useRef({ v0, v1, clampView, geometry, zoomed });
  viewRef.current = { v0, v1, clampView, geometry, zoomed };
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    function onWheel(e: WheelEvent) {
      const { v0, v1, clampView, geometry, zoomed } = viewRef.current;
      if (!geometry) return;
      const w = v1 - v0;
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        const px = e.clientX - el!.getBoundingClientRect().left;
        const at = v0 + ((px - PAD.left) / geometry.plotW) * w;
        const k = Math.exp(Math.max(-0.5, Math.min(0.5, e.deltaY * 0.01)));
        setView(clampView(at - (at - v0) * k, at + (v1 - at) * k));
      } else if (zoomed && Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        e.preventDefault();
        const du = (e.deltaX / geometry.plotW) * w;
        setView(clampView(v0 + du, v1 + du));
      }
    }
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [geometry != null]);

  // Pointers: one drags (pans when zoomed), two pinch. A press that barely moves is a click (or, by touch, a tap).
  const press = useRef<{ pointers: Map<number, number>; startX: number; moved: boolean; base: View; pinch?: { dist: number; at: number } } | null>(null);

  if (data === null) return null; // no rated matches: no chart
  const shown = hover != null ? points[hover] : null;

  function localX(clientX: number) {
    return clientX - (svg.current?.getBoundingClientRect().left ?? 0);
  }
  function pick(px: number) {
    if (!geometry || !geometry.inView.length) return setHover(null);
    let best = geometry.inView[0];
    for (const i of geometry.inView) if (Math.abs(geometry.xs[i] - px) < Math.abs(geometry.xs[best] - px)) best = i;
    setHover(best);
    return best;
  }
  function uAt(px: number) {
    return v0 + ((px - PAD.left) / (geometry?.plotW || 1)) * (v1 - v0);
  }
  function zoomBy(k: number, at = (v0 + v1) / 2) {
    setView(clampView(at - (at - v0) * k, at + (v1 - at) * k));
  }

  function onPointerDown(e: React.PointerEvent<SVGSVGElement>) {
    const px = localX(e.clientX);
    if (!press.current) press.current = { pointers: new Map(), startX: px, moved: false, base: [v0, v1] };
    press.current.pointers.set(e.pointerId, px);
    e.currentTarget.setPointerCapture(e.pointerId);
    if (press.current.pointers.size === 2) {
      const [a, b] = [...press.current.pointers.values()];
      press.current.pinch = { dist: Math.max(10, Math.abs(a - b)), at: uAt((a + b) / 2) };
      press.current.base = [v0, v1];
      press.current.moved = true;
    }
    if (e.pointerType !== "mouse" && press.current.pointers.size === 1 && !zoomed) pick(px);
  }
  function onPointerMove(e: React.PointerEvent<SVGSVGElement>) {
    const px = localX(e.clientX);
    const p = press.current;
    if (!p || !p.pointers.has(e.pointerId)) return void (e.pointerType === "mouse" && pick(px));
    p.pointers.set(e.pointerId, px);
    if (p.pinch && p.pointers.size >= 2) {
      const [a, b] = [...p.pointers.values()];
      const k = p.pinch.dist / Math.max(10, Math.abs(a - b));
      const [b0, b1] = p.base, at = p.pinch.at;
      setView(clampView(at - (at - b0) * k, at + (b1 - at) * k));
      setHover(null);
      return;
    }
    if (Math.abs(px - p.startX) > 4) p.moved = true;
    if (zoomed && p.moved && geometry) {
      const du = ((px - p.startX) / geometry.plotW) * (p.base[1] - p.base[0]);
      setView(clampView(p.base[0] - du, p.base[1] - du));
      setHover(null);
    } else if (e.pointerType !== "mouse" || !p.moved) pick(px);
  }
  function onPointerUp(e: React.PointerEvent<SVGSVGElement>) {
    const p = press.current;
    if (!p) return;
    p.pointers.delete(e.pointerId);
    if (p.pointers.size) {
      // One finger left after a pinch: carry on panning from here.
      const [rest] = [...p.pointers.values()];
      p.pinch = undefined; p.startX = rest; p.base = [viewRef.current.v0, viewRef.current.v1];
      return;
    }
    press.current = null;
    if (p.moved || e.type === "pointercancel") return;
    const px = localX(e.clientX);
    // A mouse click opens the match; a tap shows it first and opens it on a second tap.
    const before = hover;
    const i = pick(px);
    if (i == null || !points[i]?.match_id) return;
    if (e.pointerType === "mouse" || before === i) navigate(`/match/${points[i].match_id}`);
  }

  const result = (p: EloPoint) => p.result === 1 ? t("won", "победа") : p.result === 0 ? t("lost", "поражение") : t("draw", "ничья");
  const right = width - PAD.right;
  const visible = (px: number) => px >= PAD.left - 0.5 && px <= right + 0.5;
  return (
    <section className="player-box elo-chart-box">
      <div className="elo-chart-head">
        <h2 className="player-box-title">{t("Elo over time", "Эло за всё время")}</h2>
        {geometry && points.length > 2 && (
          <div className="elo-zoom" role="group" aria-label={t("Zoom", "Масштаб")}>
            <button type="button" onClick={() => zoomBy(1 / 1.6)} disabled={v1 - v0 <= minSpan + 1e-6} aria-label={t("Zoom in", "Приблизить")}>+</button>
            <button type="button" onClick={() => zoomBy(1.6)} disabled={!zoomed} aria-label={t("Zoom out", "Отдалить")}>−</button>
            <button type="button" onClick={() => setView(null)} disabled={!zoomed}>{t("All", "Всё")}</button>
          </div>
        )}
      </div>
      <div className="elo-chart" ref={box}>
        {!data ? <p className="match-empty">…</p> : geometry && (
          <svg ref={svg} width={width} height={HEIGHT} role="img"
            aria-label={t(`Elo from ${START} to ${data.elo.rating} over ${points.length} matches`, `Эло от ${START} до ${data.elo.rating} за ${points.length} матчей`)}
            onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
            onPointerLeave={(e) => { if (e.pointerType === "mouse" && !press.current) setHover(null); }}
            className={zoomed ? "is-zoomed" : undefined}
            style={{ cursor: press.current?.moved ? "grabbing" : shown?.match_id ? "pointer" : zoomed ? "grab" : "default" }}>
            <defs>
              <clipPath id={clip}><rect x={PAD.left} y={0} width={geometry.plotW} height={HEIGHT} /></clipPath>
            </defs>
            {yTicks(geometry.lo, geometry.hi).map((v) => (
              <g key={v}>
                <line className="elo-grid" x1={PAD.left} x2={right} y1={geometry.y(v)} y2={geometry.y(v)} />
                <text className="elo-axis" x={PAD.left - 6} y={geometry.y(v)} textAnchor="end" dominantBaseline="middle">{v}</text>
              </g>
            ))}
            <g clipPath={`url(#${clip})`}>
              {axis.breaks.map((b) => {
                const x1 = geometry.xs[b.from], x2 = geometry.xs[b.to];
                if (x2 < PAD.left || x1 > right) return null;
                const mid = (x1 + x2) / 2;
                return (
                  <g key={b.to}>
                    <rect className="elo-break" x={x1 + 3} width={Math.max(0, x2 - x1 - 6)} y={PAD.top} height={geometry.plotH} />
                    {x2 - x1 >= 46 && (
                      <text className="elo-break-label" x={mid} y={PAD.top + 9} textAnchor="middle">{pauseLabel(b.days, t)}</text>
                    )}
                  </g>
                );
              })}
              {geometry.lo <= START && geometry.hi >= START && (
                <line className="elo-start" x1={PAD.left} x2={right} y1={geometry.y(START)} y2={geometry.y(START)} />
              )}
              <path className="elo-join" d={geometry.joins} />
              <path className="elo-line" d={geometry.solid} />
              {geometry.dots && geometry.inView.map((i) => (
                <circle key={i} className={`elo-point ${points[i].result === 1 ? "is-win" : points[i].result === 0 ? "is-loss" : ""}`}
                  cx={geometry.xs[i]} cy={geometry.ys[i]} r={2.5} />
              ))}
              {visible(geometry.xs[geometry.peak]) && (
                <>
                  <circle className="elo-peak" cx={geometry.xs[geometry.peak]} cy={geometry.ys[geometry.peak]} r={4} />
                  <text className="elo-label" x={geometry.xs[geometry.peak]} y={geometry.ys[geometry.peak] - 9}
                    textAnchor={geometry.xs[geometry.peak] > right - 40 ? "end" : geometry.xs[geometry.peak] < PAD.left + 40 ? "start" : "middle"}>
                    {t("peak", "пик")} {points[geometry.peak].elo}
                  </text>
                </>
              )}
              {shown && hover != null && visible(geometry.xs[hover]) && (
                <g>
                  <line className="elo-cross" x1={geometry.xs[hover]} x2={geometry.xs[hover]} y1={PAD.top} y2={HEIGHT - PAD.bottom} />
                  <circle className="elo-dot" cx={geometry.xs[hover]} cy={geometry.ys[hover]} r={4.5} />
                </g>
              )}
            </g>
            {geometry.months.map((m) => (
              <g key={m.x}>
                <line className="elo-tick" x1={m.x} x2={m.x} y1={HEIGHT - PAD.bottom} y2={HEIGHT - PAD.bottom + 4} />
                <text className="elo-axis" x={m.x} y={HEIGHT - 8} textAnchor="middle">{m.label}</text>
              </g>
            ))}
          </svg>
        )}
        {shown && geometry && hover != null && visible(geometry.xs[hover]) && (
          <div className="elo-tip" style={{ left: Math.min(Math.max(geometry.xs[hover], 90), width - 90), top: Math.max(geometry.ys[hover] - 12, 0) }}>
            <strong>{shown.elo}</strong>
            <span className={shown.change >= 0 ? "elo-up" : "elo-down"}> {shown.change >= 0 ? "+" : "−"}{Math.abs(shown.change).toFixed(1)}</span>
            <div>{result(shown)} · {shown.opponent.name}</div>
            <div className="elo-tip-meta">{shown.tournament} · {date(shown.date)}</div>
          </div>
        )}
        {geometry && zoomed && (
          <div className="elo-scroll" aria-hidden="true" style={{ marginLeft: PAD.left, marginRight: PAD.right }}>
            <div className="elo-scroll-thumb" style={{ left: `${((v0 - full[0]) / span) * 100}%`, width: `${((v1 - v0) / span) * 100}%` }} />
          </div>
        )}
      </div>
      {geometry && points.length > 2 && (
        <p className="elo-hint">{t("Pinch or Ctrl + wheel to zoom, drag to move. Long breaks are squeezed.", "Щипок или Ctrl + колёсико — приблизить, перетаскивание — сдвинуть. Долгие паузы сжаты.")}</p>
      )}
      {data && (
        <details className="elo-table">
          <summary className="player-label">{t("As a table", "Таблицей")}</summary>
          <table>
            <thead><tr><th>{t("Date", "Дата")}</th><th>{t("Opponent", "Соперник")}</th><th>{t("Result", "Итог")}</th><th>±</th><th>{t("Elo", "Эло")}</th></tr></thead>
            <tbody>
              {[...points].reverse().map((p, i) => (
                <tr key={i}>
                  <td className="gitv-date">{date(p.date)}</td><td>{p.opponent.name}</td><td>{result(p)}</td>
                  <td className={p.change >= 0 ? "elo-up" : "elo-down"}>{p.change >= 0 ? "+" : "−"}{Math.abs(p.change).toFixed(1)}</td><td>{p.elo}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  );
}
