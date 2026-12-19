import type { Route } from "./+types/top";
import { TopPage } from "../top/TopPage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";

export function meta({ matches, location, params }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t(`Top players of ${params.year} in Genshin Abyss · GITV`, `Лучшие игроки ${params.year} года в Бездне Genshin · GITV`),
    t(`The best Genshin Impact Spiral Abyss tournament players of ${params.year}, place by place.`, `Лучшие игроки турниров по Витой Бездне Genshin Impact за ${params.year} год, место за местом.`),
  );
}

export default function Top() {
  return <TopPage />;
}
