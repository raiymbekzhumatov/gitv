import type { Route } from "./+types/games.high-low";
import { HighLowPage } from "../games/HighLowPage";
import { metaLang } from "../i18n";

export function meta({ matches }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return [
    { title: t("High Low · GITV", "High Low · GITV") },
    { name: "description", content: t("Two Abyss tournament players, one statistic: guess who has the better number.", "Два игрока турниров по Бездне, один показатель: угадайте, у кого он лучше.") },
  ];
}

export default function HighLow() {
  return <HighLowPage />;
}
