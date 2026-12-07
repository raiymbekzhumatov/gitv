import type { Route } from "./+types/compare";
import { ComparePage } from "../player/ComparePage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Compare Genshin Abyss Players: Head-to-Head · GITV", "Сравнение игроков Бездны Genshin: личные встречи · GITV"),
    t("Two Genshin Impact Spiral Abyss tournament players side by side: statistics, Elo and their head-to-head record.", "Два игрока турниров по Витой Бездне Genshin Impact рядом: статистика, Эло и личные встречи."),
  );
}

export default function Compare({ params }: Route.ComponentProps) {
  return <ComparePage playerId={params.playerId} otherId={params.otherId} />;
}
