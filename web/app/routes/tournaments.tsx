import type { Route } from "./+types/tournaments";
import { TournamentsPage } from "../tournament/TournamentsPage";
import { metaLang } from "../i18n";
import { API } from "../preview.server";
import type { TournamentRow } from "../tournament/api";

export function meta({ matches }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return [
    { title: t("Tournaments · GITV", "Турниры · GITV") },
    { name: "description", content: t("Every imported tournament with its winner and places.", "Все турниры с победителями и местами.") },
  ];
}

// The list the page needs is asked for here, on the server, so the first render has the tournaments on screen
// instead of "Couldn't load the tournaments.". The API is reached by its absolute address (preview.server.ts's API),
// because fetchTournamentList uses a path that only works in a browser.
export async function loader({ request }: Route.LoaderArgs): Promise<TournamentRow[] | null> {
  try {
    const response = await fetch(`${API}/api/v1/tournaments`, { signal: AbortSignal.timeout(2000) });
    return response.ok ? ((await response.json()) as TournamentRow[] | null) : null;
  } catch {
    // The API slow or down: the page still renders, and shows its message until its own fetch answers.
    return null;
  }
}

export default function Tournaments({ loaderData }: Route.ComponentProps) {
  return <TournamentsPage initial={loaderData} />;
}
