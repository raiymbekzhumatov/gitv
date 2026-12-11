import { useState } from "react";
import { Link } from "react-router";
import { Navbar } from "../components/Navbar";
import { Brand } from "../components/Brand";
import { useLang } from "../i18n";
import { useCached } from "../cached";
import { hpShort, useText } from "../abyss/AbyssView";
import type { Resistance, Shield } from "../abyss/api";
import { fetchOnslaught, fetchOnslaughts, type BossDetail, type Edge, type OnslaughtDetail, type OnslaughtSummary } from "./api";
import type { StygianInitial } from "../routes/stygian";
import "../abyss/abyss.css";
import "./stygian.css";

const ELEMENT_RU: Record<string, string> = {
  Pyro: "Пиро", Hydro: "Гидро", Cryo: "Крио", Electro: "Электро", Anemo: "Анемо", Geo: "Гео", Dendro: "Дендро",
  Physical: "Физ.", All: "Все",
};

function useOnslaught(id: string, initial?: OnslaughtDetail | null) {
  const { t } = useLang();
  const { data, error } = useCached(`stygian:${id}`, (signal) => fetchOnslaught(id, signal), t("Couldn't load the Onslaught.", "Не удалось загрузить натиск."), initial);
  const phase = data && (id === "current" || String(data.id) === id) ? data : null;
  return { phase, error: phase ? "" : error };
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <main className="gitv-page">
      <div className="gitv-frame player-frame">
        <Navbar />
        <div className="gitv-content">
          <Brand />
          <div className="player-content match-content">{children}</div>
        </div>
      </div>
    </main>
  );
}

function Header({ phase }: { phase: OnslaughtDetail }) {
  const { t, date, lang } = useLang();
  const ru = lang === "ru";
  return (
    <header className="player-box player-header">
      <div className="player-label tourney-kicker">
        <Link className="player-match-link" to="/stygian">{t("Stygian Onslaught", "Стигийский натиск")}</Link>
        {phase.running && <span className="match-tag abyss-now">{t("Now", "Сейчас")}</span>}
        {phase.upcoming && <span className="match-tag abyss-next">{t("Next", "Следующий")}</span>}
      </div>
      <h1 className="player-nickname">{t("Version", "Версия")} {phase.version}</h1>
      <p className="player-fullname">{date(phase.starts_on)} – {date(phase.ends_on)}</p>
      {phase.upcoming && <p className="player-note">{t("Not out yet: from the beta, it may still change before it starts.",
        "Ещё не вышел: данные из беты, до старта могут измениться.")}</p>}
      <div className="player-records">
        <div className="player-record"><span className="player-label">{t("HP, difficulty 5", "HP, сложность 5")}</span><span className="player-value">{hpShort(phase.hp5, ru)}</span></div>
        <div className="player-record"><span className="player-label">{t("HP, difficulty 6", "HP, сложность 6")}</span><span className="player-value">{hpShort(phase.hp6, ru)}</span></div>
      </div>
    </header>
  );
}

function shieldText(s: Shield, ru: boolean) {
  if (s.hp != null) return ru ? `щит ${s.hp.toLocaleString("ru-RU")} HP` : `${s.hp.toLocaleString("en-GB")} HP shield`;
  if (s.hits != null) return ru ? `щит на ${s.hits} ударов` : `${s.hits}-hit shield`;
  const name = s.element ? (ru ? ELEMENT_RU[s.element] ?? s.element : s.element) : "";
  return ru ? `${name}-щит ${s.units} ед.` : `${name} shield ${s.units} U`;
}

function ResLine({ group, label }: { group: Resistance[]; label: string }) {
  const { lang } = useLang();
  const ru = lang === "ru";
  return (
    <span className="abyss-res">
      {label}{" "}
      {group.map((r, i) => (
        <span key={i} className={r.value.startsWith("-") ? "is-low" : r.value === "0%" ? "" : "is-high"}>
          {r.elements.map((e) => (ru ? ELEMENT_RU[e] ?? e : e)).join("/")} {r.value}{i < group.length - 1 ? "; " : ""}
        </span>
      ))}
    </span>
  );
}

function Edges({ items, label, good }: { items: Edge[]; label: string; good: boolean }) {
  if (!items.length) return null;
  return (
    <div className={`stygian-edge ${good ? "is-good" : "is-bad"}`}>
      <span className="player-label">{label}</span>
      {items.map((e, i) => (
        <span className="stygian-edge-item" key={i}>
          {e.icons.map((src) => <img src={src} alt="" width={20} height={20} loading="lazy" key={src} />)}
          {e.text && <span>{e.text}</span>}
        </span>
      ))}
    </div>
  );
}

function BossCard({ boss }: { boss: BossDetail }) {
  const { t, lang } = useLang();
  const tx = useText();
  const ru = lang === "ru";
  const [open, setOpen] = useState(false);
  return (
    <section className="player-box stygian-boss">
      <div className="stygian-boss-top">
        {boss.image ? <img className="stygian-boss-image" src={boss.image} alt="" loading="lazy" /> : <span className="stygian-boss-image is-empty" />}
        <div className="stygian-boss-text">
          <span className="player-label">{boss.title}</span>
          <h2 className="stygian-boss-name">{boss.name}</h2>
          <span className="stygian-boss-variant">{boss.variant}{boss.level != null && <span className="player-label"> · {t("Lv.", "Ур.")} {boss.level}</span>}</span>
          <div className="stygian-hp">
            <span><span className="player-label">{t("Diff. 5", "Сл. 5")}</span> <b title={boss.hp5?.toLocaleString(ru ? "ru-RU" : "en-GB")}>{hpShort(boss.hp5, ru)}</b></span>
            <span><span className="player-label">{t("Diff. 6", "Сл. 6")}</span> <b title={boss.hp6?.toLocaleString(ru ? "ru-RU" : "en-GB")}>{hpShort(boss.hp6, ru)}</b></span>
          </div>
        </div>
      </div>
      <div className="stygian-facts">
        {boss.resistances.map((g, i) => <ResLine group={g} key={i} label={i === 0 ? t("RES", "Сопр.") : t("In state", "В фазе")} />)}
        {boss.shields.length > 0 && <span className="abyss-res">{boss.shields.map((s) => shieldText(s, ru)).join(", ")}</span>}
        <Edges items={boss.advantage} label={t("Strong:", "Хорошо:")} good />
        <Edges items={boss.disadvantage} label={t("Weak:", "Плохо:")} good={false} />
      </div>
      {boss.buffs.length > 0 && (
        <div className="stygian-buffs">
          {boss.buffs.map((b, i) => <p key={i}><b>{b.name}.</b> {tx(b.desc)}</p>)}
        </div>
      )}
      {boss.mechanics.length > 0 && (
        <>
          <button type="button" className="player-control stygian-more" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? t("Hide the mechanics", "Скрыть механики") : t("Show the mechanics", "Показать механики")}
          </button>
          {open && (
            <div className="abyss-guide-body">
              {boss.mechanics.map((m, i) => (
                <div key={i}>
                  <b>{tx(m.title)}</b>
                  {m.lines.map((l, j) => <p key={j}>{tx(l)}</p>)}
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Bosses({ phase }: { phase: OnslaughtDetail }) {
  return <div className="stygian-bosses">{phase.bosses.map((b) => <BossCard boss={b} key={b.id} />)}</div>;
}

function Archive({ current, initial }: { current: number | null; initial: OnslaughtSummary[] | null }) {
  const { t, date, lang } = useLang();
  const { data } = useCached("stygian-phases", fetchOnslaughts, "", initial);
  if (!data) return null;
  return (
    <section className="player-box">
      <h2 className="player-box-title">{t("All Onslaughts", "Все натиски")}</h2>
      {data.map((r) => (
        <Link className={`abyss-archive-row stygian-archive-row${r.id === current ? " is-current" : ""}`} to={`/stygian/${r.id}`} key={r.id}>
          <span className="abyss-archive-ver">{r.version}{r.upcoming && <span className="match-tag abyss-next">{t("Next", "Следующий")}</span>}</span>
          <span className="gitv-date">{date(r.starts_on)} – {date(r.ends_on)}</span>
          <span className="abyss-archive-bosses" aria-hidden>
            {r.bosses.map((b) => b.icon ? <img className="abyss-monster-icon" src={b.icon} alt="" width={26} height={26} loading="lazy" key={b.id} /> : null)}
          </span>
          <span className="player-ellipsis">{r.bosses.map((b) => b.name).join(" · ")}</span>
          <span>HP {hpShort(r.hp6, lang === "ru")}</span>
        </Link>
      ))}
    </section>
  );
}

function Credit() {
  const { t } = useLang();
  return (
    <p className="player-note abyss-credit">
      {t("Onslaught data: ", "Данные натиска: ")}<a href="https://alioth.wiki/en/gi/stygian" target="_blank" rel="noopener noreferrer" className="player-match-link">alioth.wiki</a>
      {t(". Boss pictures and icons © HoYoverse.", ". Картинки боссов и иконки © HoYoverse.")}
    </p>
  );
}

// /stygian: the Onslaught running now (or the next one between two), then the archive.
export function StygianPage({ initial }: { initial: StygianInitial }) {
  const { phase, error } = useOnslaught("current", initial.phase);
  const { t } = useLang();
  return (
    <Frame>
      {error ? <div className="player-box player-message">{error}</div>
        : !phase ? <div className="player-box player-message">{t("Loading the Onslaught…", "Загрузка натиска…")}</div>
        : <><Header phase={phase} /><Bosses phase={phase} /></>}
      <Archive current={phase?.id ?? null} initial={initial.phases} />
      <Credit />
    </Frame>
  );
}

// /stygian/:phaseId
export function StygianPhasePage({ phaseId }: { phaseId: string }) {
  const { phase, error } = useOnslaught(phaseId);
  const { t } = useLang();
  return (
    <Frame>
      {error ? <div className="player-box player-message">{error}</div>
        : !phase ? <div className="player-box player-message">{t("Loading the Onslaught…", "Загрузка натиска…")}</div>
        : <><Header phase={phase} /><Bosses phase={phase} /><Credit /></>}
    </Frame>
  );
}
