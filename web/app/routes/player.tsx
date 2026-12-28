import type { Route } from "./+types/player";
import { PlayerPage } from "../player/PlayerPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { pageData, previewFor, serverAnswer } from "../preview.server";
import { playerFilters, playerPath, type PlayerDetail } from "../player/api";

// The link preview and the player itself, so the page's first HTML (what search engines read) has the statistics.
export async function loader({ params, request }: Route.LoaderArgs) {
  const filters = playerFilters(new URL(request.url).searchParams);
  const [preview, answer] = await Promise.all([
    previewFor("player", params.playerId, request),
    serverAnswer<PlayerDetail>(playerPath(params.playerId, filters)),
  ]);
  // Both have to say so: a player who exists can have no games under the address's filters
  return pageData({ ...preview, initial: answer.initial, missing: preview.missing && answer.missing });
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Abyss Player Statistics · GITV", "Статистика игрока Бездны Genshin · GITV"), t("Genshin Impact Spiral Abyss tournament player: Elo rating, statistics and match history.", "Игрок турниров по Витой Бездне Genshin Impact: рейтинг Эло, статистика и история матчей."), t("Genshin Abyss Player Stats", "Игрок Бездны Genshin"));
}

export default function Player({ params, loaderData }: Route.ComponentProps) {
  return <PlayerPage playerId={params.playerId} initial={loaderData?.initial ?? null} />;
}
