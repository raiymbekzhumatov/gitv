import type { Route } from "./+types/games.high-low";
import { HighLowPage } from "../games/HighLowPage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("High Low: Genshin Abyss Player Guessing Game · GITV", "High Low: угадай игрока Бездны Genshin · GITV"),
    t("Two Genshin Impact Abyss tournament players, one statistic: guess who has the better number.", "Два игрока турниров по Бездне Genshin Impact, один показатель: угадайте, у кого он лучше."),
  );
}

export default function HighLow() {
  return <HighLowPage />;
}
