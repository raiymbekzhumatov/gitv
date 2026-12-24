// The public match endpoint (GET /api/v1/matches/{id}); shapes mirror api/app/routers/matches.py.

import { getJson } from "../api";
import { authRequest } from "../auth/client";

export type Character = { id: string; name: string; name_ru?: string | null; icon: string | null; rarity: number | null };
export type TeamMember = { character: Character; level: number | null; constellation: number | null; weapon: Character | null; weapon_level: number | null; refinement: number | null };
export type Result = "W" | "L" | "D" | "—";
export type GamePlayer = { slot: number; name: string; user_id: string | null; clear_time: number; adjusted_time: number; restarts: number; rooms: number[] | null; result: Result; team: TeamMember[] };
export type DraftMove = { seq: number; slot: number | null; type: string; character: Character | null; at: string | null; pick_s_left: number | null; reserve_s_left: number | null };
export type Game = {
  id: string; game_no: number; status: string; first_pick_slot: number | null; started_at: string | null; finished_at: string | null; url: string | null;
  technical: boolean; technical_reasons: string[]; winner_slot: number | null; players: GamePlayer[]; moves: DraftMove[];
  // Event organizers and admins may enter its times and give a technical defeat in it by hand
  editable: boolean;
  // Who entered its times by hand, if anyone did
  filled_by: string | null;
  // Who gave its technical defeat by hand; null when it's told from the times, or there's none
  technical_by: string | null;
  // Who annulled its result by hand: shown, but it counts for nothing (no winner, not in the score or stats)
  annulled_by?: string | null;
};
export type ResultSource = "manual" | "challonge" | "technical" | "time" | null;
export type Organizer = { id: string; name: string; played: boolean };
export type MatchSide = { name: string; user_id: string | null; games_won: number; total_time: number | null };
export type MatchDetail = {
  id: string; tournament_id: string; tournament: string; organizer: Organizer | null; created_at: string; system: string | null; mode: string | null; is_official: boolean;
  free_restarts: number | null; paid_restarts: number[]; sides: MatchSide[]; winner: number | null; technical: boolean;
  // How the winner is known: set by hand, the tournament's Challonge bracket, a technical defeat or the total time
  result_source: ResultSource; games: Game[];
  // Who set the winner by hand on the site
  winner_set_by: string | null;
  // The draft-site organizer the tournament counts under (after merges): members running it may fill in its results
  organizer_id?: string | null;
  // A match of a tournament played only on Challonge: the result, no games
  challonge_only: boolean;
  // That bracket on Challonge; null for one entered by hand
  challonge_url: string | null;
  // The Abyss phase running on the match's day
  abyss_phase: number | null;
  // One of its players was removed from the tournament: the match counts for nothing
  removed_player?: boolean;
  // Its games cancelled by hand as never played: off the page and out of everything, listed for editors to bring back
  cancelled_games?: CancelledGame[];
  // Who cancelled the whole match as never played: it counts for nothing and isn't listed
  cancelled_by?: string | null;
};
export type CancelledMatch = { id: string; name: string; cancelled_by: string; cancelled_at: string };
export type CancelledGame = { id: string; game_no: number; cancelled_by: string };

export function fetchMatch(id: string, signal?: AbortSignal) {
  return getJson<MatchDetail>(`/api/v1/matches/${encodeURIComponent(id)}`, {
    signal,
    notFound: ["This match doesn't exist or hasn't been imported yet.", "Такого матча нет или он ещё не импортирован."],
    failed: ["Couldn't load the match. Try again.", "Не удалось загрузить матч. Попробуйте ещё раз."],
  });
}

export type MatchSummary = { id: string; tournament_id: string; tournament: string; created_at: string; played_at: string; sides: MatchSide[]; winner: number | null; technical: boolean; result_source: ResultSource; games: number };
export type MatchList = { items: MatchSummary[]; total: number };
export type TournamentItem = { id: string; title: string; organizer?: Organizer | null; matches: number; last_match: string | null };

export function fetchMatches(params: { q?: string; tournament?: string; limit: number; offset: number }, signal?: AbortSignal) {
  const query = new URLSearchParams({ limit: String(params.limit), offset: String(params.offset) });
  if (params.q) query.set("q", params.q);
  if (params.tournament) query.set("tournament", params.tournament);
  return getJson<MatchList>(`/api/v1/matches?${query}`, { signal });
}

export type Place = { place: number; player: Organizer };
export type TournamentGroup = { tournament: TournamentItem; places: Place[]; items: MatchSummary[] };
export type GroupedMatches = { groups: TournamentGroup[]; total: number; matches: number };

// Matches grouped by tournament, paged by tournament (limit = tournaments per page).
export function fetchMatchesByTournament(params: { q?: string; tournament?: string; limit: number; offset: number }, signal?: AbortSignal) {
  const query = new URLSearchParams({ limit: String(params.limit), offset: String(params.offset) });
  if (params.q) query.set("q", params.q);
  if (params.tournament) query.set("tournament", params.tournament);
  return getJson<GroupedMatches>(`/api/v1/matches/by-tournament?${query}`, { signal });
}

export function fetchTournaments(signal?: AbortSignal) {
  return getJson<TournamentItem[]>("/api/v1/matches/tournaments", { signal });
}

export type TopPick = {
  tournament: { id: string; title: string }; date: string;
  character: Character & { splash: string | null; card: string | null };
  picks: number; games: number; pick_rate: number | null; wins: number; winrate: number | null;
};

export type PopularCharacters = {
  // null: over all tournaments
  tournament: { id: string; title: string } | null; tournaments: number; date: string; games: number;
  // The Abyss phase counted; current false: the one before, until a tournament has been played on the current one
  abyss: { id: number; version: string; starts_on: string; current: boolean } | null;
  // score = picks + bans; presence = % of games where it was picked or banned
  characters: { character: Character & { splash: string | null; card: string | null }; picks: number; bans: number; score: number; presence: number | null; pick_winrate: number | null; avg_constellation: number | null }[];
};

// The most popular characters of the current Abyss (picks and bans both count; see the API for when it's the one
// before); null without data.
export function fetchPopularCharacters(limit = 5, signal?: AbortSignal) {
  return getJson<PopularCharacters | null>(`/api/v1/matches/popular-characters?limit=${limit}&abyss=true`, { signal });
}

// The most picked character of the latest tournament (home page promo); null when there's no data.
export function fetchTopPick(signal?: AbortSignal) {
  return getJson<TopPick | null>("/api/v1/matches/top-pick", { signal });
}

// members: the tournaments it stands for (a qualifier round's groups), else itself
export type LiveTournament = { id: string; title: string; system: string | null; started_at: string | null; image: string | null; imported_matches: number; discord: string | null; members: string[] };

// Tournaments running on the site now (the API asks the site for them at most once an hour).
export function fetchLiveTournaments(signal?: AbortSignal) {
  return getJson<LiveTournament[]>("/api/v1/matches/live-tournaments", { signal });
}

// A game's status is the site's: NOT_STARTED, FINISHED, or the draft or game under way; url opens its draft there.
export type LiveGame = { game_no: number; status: string; url: string | null };
export type LiveMatch = {
  id: string; tournament_id: string; tournament: string; created_at: string;
  players: { id: string | null; name: string }[]; games: LiveGame[];
  // One of its games is being drafted or played now
  started: boolean;
};

// Unfinished matches of the running tournaments (at most two minutes old), the ones being played first.
export function fetchLiveMatches(tournament?: string, signal?: AbortSignal) {
  const query = tournament ? `?tournament=${encodeURIComponent(tournament)}` : "";
  return getJson<LiveMatch[]>(`/api/v1/matches/live-matches${query}`, { signal });
}

// An upcoming match that won't be played on the tournament site, resolved by an admin or the tournament's organizer:
// side wins technically (counted like a forfeit on Challonge), or null, "won't be played". It leaves the list.
export function resolveLiveMatch(liveId: string, side: number | null) {
  return authRequest<null>("PUT", `/matches/live-matches/${encodeURIComponent(liveId)}/result`, { side });
}

export function unresolveLiveMatch(liveId: string) {
  return authRequest<null>("DELETE", `/matches/live-matches/${encodeURIComponent(liveId)}/result`);
}

// Results filled in by hand by event organizers and admins (api/app/services/manual_results.py).
export type RoomEntry = { slot: number; rooms: number[]; restarts: number };

export function fillGameResult(matchId: string, gameId: string, players: RoomEntry[]) {
  return authRequest<MatchDetail>("PUT", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/result`, { players });
}

export function clearGameResult(matchId: string, gameId: string) {
  return authRequest<MatchDetail>("DELETE", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/result`);
}

// A technical defeat given to the game's player in this slot by hand: it comes before whatever the times say.
export function setTechnicalDefeat(matchId: string, gameId: string, slot: number) {
  return authRequest<MatchDetail>("PUT", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/technical`, { slot });
}

export function clearTechnicalDefeat(matchId: string, gameId: string) {
  return authRequest<MatchDetail>("DELETE", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/technical`);
}

// Annuls the game's result: it stays on the page but counts for nothing, until taken back.
export function annulGame(matchId: string, gameId: string) {
  return authRequest<MatchDetail>("PUT", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/annulled`);
}

// Cancels a game that was never played: it leaves the page and counts for nothing, whatever was entered for it by
// hand, until taken back with restoreGame.
export function cancelGame(matchId: string, gameId: string) {
  return authRequest<MatchDetail>("PUT", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/cancelled`);
}

// Cancels a whole match as never played (one with games, a Challonge-only or a hand-resolved one): it leaves the
// lists and counts for nothing, until taken back; its tournament's page lists it for that.
export function cancelMatch(matchId: string) {
  return authRequest<null>("PUT", `/matches/${encodeURIComponent(matchId)}/cancelled`);
}

export function restoreMatch(matchId: string) {
  return authRequest<null>("DELETE", `/matches/${encodeURIComponent(matchId)}/cancelled`);
}

export function fetchCancelledMatches(tournamentId: string, signal?: AbortSignal) {
  return getJson<CancelledMatch[]>(`/api/v1/matches/cancelled?tournament=${encodeURIComponent(tournamentId)}`, { signal });
}

export function restoreGame(matchId: string, gameId: string) {
  return authRequest<MatchDetail>("DELETE", `/matches/${encodeURIComponent(matchId)}/games/${encodeURIComponent(gameId)}/annulled`);
}

export function setMatchWinner(matchId: string, side: number) {
  return authRequest<MatchDetail>("PUT", `/matches/${encodeURIComponent(matchId)}/winner`, { side });
}

export function clearMatchWinner(matchId: string) {
  return authRequest<MatchDetail>("DELETE", `/matches/${encodeURIComponent(matchId)}/winner`);
}

// Reads the match's games again from the draft site; games with times filled in by hand keep them (their numbers in kept).
export type Refetched = { games: number; kept: number[]; errors: number; match: MatchDetail };

export function refetchMatch(matchId: string) {
  return authRequest<Refetched>("POST", `/matches/${encodeURIComponent(matchId)}/refetch`);
}
