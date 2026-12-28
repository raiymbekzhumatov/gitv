import type { Route } from "./+types/top";
import { TopPage } from "../top/TopPage";
import { metaLang } from "../i18n";
import { noPreview, siteMeta } from "../preview";
import { pageData, serverAnswer } from "../preview.server";
import type { TopList } from "../top/api";

// The public list for the first render (what search engines read, no "Loading…"); a super admin's drafts come after.
export async function loader({ params }: Route.LoaderArgs) {
  return pageData(await serverAnswer<TopList>(`/api/v1/top-players/${encodeURIComponent(params.year)}`));
}

export const clientLoader = noPreview;

export function meta({ matches, location, params }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t(`Top players of ${params.year} in Genshin Abyss · GITV`, `Лучшие игроки ${params.year} года в Бездне Genshin · GITV`),
    t(`The best Genshin Impact Spiral Abyss tournament players of ${params.year}, place by place.`, `Лучшие игроки турниров по Витой Бездне Genshin Impact за ${params.year} год, место за местом.`),
  );
}

export default function Top({ loaderData }: Route.ComponentProps) {
  return <TopPage initial={loaderData?.initial ?? null} />;
}
