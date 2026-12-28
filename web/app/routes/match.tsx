import type { Route } from "./+types/match";
import { MatchPage } from "../match/MatchPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { pageData, previewFor, serverAnswer } from "../preview.server";
import type { MatchDetail } from "../match/api";

// The link preview and the match itself, so the page's first HTML (what search engines read) has its games.
export async function loader({ params, request }: Route.LoaderArgs) {
  const [preview, answer] = await Promise.all([
    previewFor("match", params.matchId, request),
    serverAnswer<MatchDetail>(`/api/v1/matches/${encodeURIComponent(params.matchId)}`),
  ]);
  return pageData({ ...preview, initial: answer.initial, missing: preview.missing && answer.missing });
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Abyss Tournament Match · GITV", "Матч турнира по Бездне Genshin · GITV"), t("Genshin Impact Spiral Abyss tournament match: results, clear times, teams and draft.", "Матч турнира по Витой Бездне Genshin Impact: результат, время, отряды и драфт."), t("Genshin Abyss Match", "Матч Бездны Genshin"));
}

export default function Match({ params, loaderData }: Route.ComponentProps) {
  return <MatchPage matchId={params.matchId} initial={loaderData?.initial ?? null} />;
}
