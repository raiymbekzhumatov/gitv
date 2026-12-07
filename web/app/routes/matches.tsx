import { redirect } from "react-router";
import type { Route } from "./+types/matches";
import { MatchesPage, PAGE_SIZE } from "../match/MatchesPage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";
import { API } from "../preview.server";
import type { GroupedMatches, TournamentItem } from "../match/api";

// What the page starts with: the matches of the requested page and the tournaments for its dropdown.
export type MatchesInitial = { list: GroupedMatches | null; tournaments: TournamentItem[] };

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Genshin Impact Abyss Tournament Matches · GITV", "Матчи турниров по Бездне Genshin Impact · GITV"),
    t("Genshin Impact Spiral Abyss tournament matches: results, clear times, teams, picks and bans.", "Матчи турниров по Витой Бездне Genshin Impact: результаты, время прохождения, отряды, пики и баны."),
  );
}

// A tournament's matches live on its page: old /matches?tournament=<id> links go there.
// The requested page's matches and the tournaments for the dropdown are asked for here, on the server,
// so the first render has the groups on screen instead of "Загрузка матчей…"; the API is reached by its
// absolute address (preview.server.ts's API), because the browser-side fetches use a path that only
// works in a browser. Both are asked together, with a two-second limit each.
export async function loader({ request }: Route.LoaderArgs): Promise<MatchesInitial> {
  const url = new URL(request.url);
  const tournament = url.searchParams.get("tournament");
  if (tournament) throw redirect(`/tournament/${encodeURIComponent(tournament)}`, 301);
  const q = url.searchParams.get("q") ?? "";
  const page = Math.max(1, Number(url.searchParams.get("page")) || 1);
  const query = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String((page - 1) * PAGE_SIZE) });
  if (q) query.set("q", q);
  try {
    const [listResponse, tournamentResponse] = await Promise.all([
      fetch(`${API}/api/v1/matches/by-tournament?${query}`, { signal: AbortSignal.timeout(2000) }),
      fetch(`${API}/api/v1/matches/tournaments`, { signal: AbortSignal.timeout(2000) }),
    ]);
    return {
      list: listResponse.ok ? ((await listResponse.json()) as GroupedMatches | null) : null,
      tournaments: tournamentResponse.ok ? ((await tournamentResponse.json()) as TournamentItem[]) : [],
    };
  } catch {
    // The API slow or down: the page still renders, with its own fetches answering later.
    return { list: null, tournaments: [] };
  }
}

export default function Matches({ loaderData }: Route.ComponentProps) {
  return <MatchesPage initial={loaderData} />;
}
