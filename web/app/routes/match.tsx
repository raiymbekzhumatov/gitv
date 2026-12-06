import type { Route } from "./+types/match";
import { MatchPage } from "../match/MatchPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { previewFor, serverJson } from "../preview.server";
import type { MatchDetail } from "../match/api";

// The link preview and the match itself, so the page's first HTML (what search engines read) has its games.
export async function loader({ params, request }: Route.LoaderArgs) {
  const [preview, initial] = await Promise.all([
    previewFor("match", params.matchId, request),
    serverJson<MatchDetail>(`/api/v1/matches/${encodeURIComponent(params.matchId)}`),
  ]);
  return { ...preview, initial };
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Match · GITV", "Матч · GITV"), t("Match results, teams and draft.", "Результаты матча, составы и драфт."));
}

export default function Match({ params, loaderData }: Route.ComponentProps) {
  return <MatchPage matchId={params.matchId} initial={loaderData?.initial ?? null} />;
}
