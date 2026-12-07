import type { Route } from "./+types/player";
import { PlayerPage } from "../player/PlayerPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { previewFor, serverJson } from "../preview.server";
import { playerFilters, playerPath, type PlayerDetail } from "../player/api";

// The link preview and the player itself, so the page's first HTML (what search engines read) has the statistics.
export async function loader({ params, request }: Route.LoaderArgs) {
  const filters = playerFilters(new URL(request.url).searchParams);
  const [preview, initial] = await Promise.all([
    previewFor("player", params.playerId, request),
    serverJson<PlayerDetail>(playerPath(params.playerId, filters)),
  ]);
  return { ...preview, initial };
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Player Statistics · GITV", "Статистика игрока · GITV"), t("Player statistics and match history.", "Статистика игрока и история матчей."));
}

export default function Player({ params, loaderData }: Route.ComponentProps) {
  return <PlayerPage playerId={params.playerId} initial={loaderData?.initial ?? null} />;
}
