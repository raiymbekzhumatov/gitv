import type { Route } from "./+types/tournament";
import { TournamentPage } from "../tournament/TournamentPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { redirect } from "react-router";
import { pageData, previewFor, serverAnswer } from "../preview.server";
import type { TournamentDetail } from "../tournament/api";

// The link preview and the tournament itself, so the page's first HTML (what search engines read) has its standings.
export async function loader({ params, request }: Route.LoaderArgs) {
  const [preview, answer] = await Promise.all([
    previewFor("tournament", params.tournamentId, request),
    serverAnswer<TournamentDetail>(`/api/v1/tournaments/${encodeURIComponent(params.tournamentId)}`),
  ]);
  const { initial } = answer;
  // A qualifier group opens its round's stage: one address for it
  if (initial && initial.id !== params.tournamentId) throw redirect(`/tournament/${initial.id}${new URL(request.url).search}`, 301);
  return pageData({ ...preview, initial: answer.initial, missing: preview.missing && answer.missing });
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Abyss Tournament · GITV", "Турнир по Бездне Genshin · GITV"), t("Genshin Impact Spiral Abyss tournament: standings, bracket, matches and draft stats.", "Турнир по Витой Бездне Genshin Impact: таблица, сетка, матчи и статистика драфтов."), t("Genshin Abyss Tournament", "Турнир по Бездне Genshin"));
}

export default function Tournament({ params, loaderData }: Route.ComponentProps) {
  return <TournamentPage tournamentId={params.tournamentId} initial={loaderData?.initial ?? null} />;
}
