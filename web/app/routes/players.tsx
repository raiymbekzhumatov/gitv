import type { Route } from "./+types/players";
import { PlayersPage } from "../player/PlayersPage";
import { metaLang } from "../i18n";
import { API } from "../preview.server";
import type { PlayerSummary } from "../player/api";

export function meta({ matches }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return [
    { title: t("Players · GITV", "Игроки · GITV") },
    { name: "description", content: t("Everyone who played an imported tournament match.", "Все, кто играл в матчах турниров.") },
  ];
}

// The list the page needs is asked for here, on the server, so the first render has the players on screen
// instead of "Loading players…". The API is reached by its absolute address (preview.server.ts's API),
// because the browser-side fetchPlayers uses a path that only works in a browser.
export async function loader({ request }: Route.LoaderArgs): Promise<PlayerSummary[] | null> {
  const url = new URL(request.url);
  const scope = url.searchParams.get("major") === "1" ? "major" : "all";
  try {
    const response = await fetch(`${API}/api/v1/players?scope=${scope}`, { signal: AbortSignal.timeout(2000) });
    return response.ok ? ((await response.json()) as PlayerSummary[] | null) : null;
  } catch {
    // The API slow or down: the page still renders, and shows its Loading until its own fetch answers.
    return null;
  }
}

export default function Players({ loaderData }: Route.ComponentProps) {
  return <PlayersPage initial={loaderData} />;
}
