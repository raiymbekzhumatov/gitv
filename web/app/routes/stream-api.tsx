import type { Route } from "./+types/stream-api";
import { StreamApiDocs } from "../stream-api/StreamApiDocs";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Genshin Abyss Stream Overlay API · GITV", "API для оверлеев стримов по Бездне Genshin · GITV"),
    t("Players' Elo, statistics and head-to-heads from GITV for Genshin Impact Abyss stream overlays.", "Эло, статистика и личные встречи игроков с GITV для оверлеев на стримах по Бездне Genshin Impact."),
  );
}

export default function StreamApi() {
  return <StreamApiDocs />;
}
