import type { Route } from "./+types/home";
import { Welcome } from "../home/welcome";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";
import { API } from "../preview.server";
import type { Article } from "../articles/api";
import type { Champion } from "../player/api";
import type { LiveMatch, LiveTournament, MatchList, MatchSummary, PopularCharacters, TopPick } from "../match/api";
import { localDay, type LiveStream, type ScheduledMatch, type StreamDay } from "../schedule/api";
import type { FeaturedTournament } from "../tournament/api";
import type { NewsItem } from "../news/api";
import type { Latest } from "../top/api";

export type HomeInitial = {
  topPick: TopPick | null;
  featuredTournaments: FeaturedTournament[] | null;
  popularCharacters: PopularCharacters | null;
  articles: Article[] | null;
  news: NewsItem[] | null;
  today: { matches: ScheduledMatch[] | null; streams: StreamDay[] | null; onAir: LiveStream[] | null };
  recentMatches: MatchSummary[] | null;
  live: { tournaments: LiveTournament[] | null; matches: LiveMatch[] | null };
  champions: Champion[] | null;
  top: Latest | null;
};

async function initial<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(`${API}${path}`, { signal: AbortSignal.timeout(2000) });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("GITV — Genshin Impact Spiral Abyss Tournaments & Stats", "GITV — турниры и статистика Витой Бездны Genshin Impact"),
    t("GITV tracks Genshin Impact Spiral Abyss tournaments: live matches, results, player Elo ratings, drafts and character pick, ban and win rates.", "GITV — турниры по Витой Бездне Genshin Impact: матчи в прямом эфире, результаты, рейтинг Эло игроков, драфты, пикрейт, банрейт и винрейт персонажей."), t("GITV — Genshin Impact Abyss tournaments", "GITV — турниры по Бездне Genshin Impact"),
  );
}

export async function loader(): Promise<HomeInitial> {
  const [from, to] = localDay();
  const day = new URLSearchParams({ from: from.toISOString(), to: to.toISOString() });
  const [topPick, featuredTournaments, popularCharacters, articles, news, todayMatches, todayStreams, onAir, recentPage, liveTournaments, liveMatches, champions, top] = await Promise.all([
    initial<TopPick | null>("/api/v1/matches/top-pick"),
    initial<FeaturedTournament[]>("/api/v1/tournaments/featured/all"),
    initial<PopularCharacters | null>("/api/v1/matches/popular-characters?limit=5&abyss=true"),
    initial<Article[]>("/api/v1/articles?limit=5"),
    initial<NewsItem[]>("/api/v1/news?limit=5"),
    initial<ScheduledMatch[]>(`/api/v1/schedule?${day}`),
    initial<StreamDay[]>(`/api/v1/schedule/stream?${day}`),
    initial<LiveStream[]>("/api/v1/schedule/live-streams"),
    initial<MatchList>("/api/v1/matches?limit=5&offset=0"),
    initial<LiveTournament[]>("/api/v1/matches/live-tournaments"),
    initial<LiveMatch[]>("/api/v1/matches/live-matches"),
    initial<Champion[]>("/api/v1/players/champions?limit=5"),
    initial<Latest | null>("/api/v1/top-players/latest"),
  ]);
  return {
    topPick,
    featuredTournaments,
    popularCharacters,
    articles,
    news,
    today: { matches: todayMatches, streams: todayStreams, onAir },
    recentMatches: recentPage?.items ?? null,
    live: { tournaments: liveTournaments, matches: liveMatches },
    champions,
    top,
  };
}

export default function Home({ loaderData }: Route.ComponentProps) {
  return <Welcome initial={loaderData} />;
}
