// High Low: two players, one statistic, pick who has the better number; then the right one moves to the left and a new
// player comes in on the right. The game runs on the server (api/app/services/high_low.py, routers/games.py): signed-in members only, three
// games a day (Moscow time), the top 50 active players by Elo. The page gets the names and the statistic, and both
// numbers once it has picked, so the leaderboard's scores can be trusted.

import { getJson } from "../api";
import { authRequest } from "../auth/client";

export type StatKey = "elo" | "elo_peak" | "tournaments" | "matches" | "match_wins" | "match_winrate" | "winrate" | "best_time" | "avg_time";

// The question asked, the statistic's short name next to each number, and how the number is written
export const STATS: Record<StatKey, { question: [string, string]; label: [string, string]; kind: "int" | "percent" | "seconds" }> = {
  elo: { question: ["Who has the higher Elo?", "У кого выше Эло?"], label: ["Elo", "Эло"], kind: "int" },
  elo_peak: { question: ["Whose Elo peaked higher?", "У кого выше пик Эло?"], label: ["Peak Elo", "Пик Эло"], kind: "int" },
  tournaments: { question: ["Who played more tournaments?", "Кто сыграл больше турниров?"], label: ["Tournaments", "Турниры"], kind: "int" },
  matches: { question: ["Who played more matches?", "Кто сыграл больше матчей?"], label: ["Matches", "Матчи"], kind: "int" },
  match_wins: { question: ["Who won more matches?", "Кто выиграл больше матчей?"], label: ["Matches won", "Выиграно матчей"], kind: "int" },
  match_winrate: { question: ["Whose match winrate is higher?", "У кого выше винрейт матчей?"], label: ["Match winrate", "Винрейт матчей"], kind: "percent" },
  winrate: { question: ["Whose game winrate is higher?", "У кого выше винрейт игр?"], label: ["Game winrate", "Винрейт игр"], kind: "percent" },
  best_time: { question: ["Whose best clear is faster?", "У кого быстрее лучшее прохождение?"], label: ["Best time", "Лучшее время"], kind: "seconds" },
  avg_time: { question: ["Who clears faster on average?", "Кто в среднем проходит быстрее?"], label: ["Average time", "Среднее время"], kind: "seconds" },
};

export type Side = "a" | "b";
export type Player = { id: string; name: string };
// seconds_left: until the pick stops counting, by the server's clock
// champion: the left player (the previous round's right one), challenger: the new one on the right
export type Round = { no: number; stat: StatKey; lower: boolean; champion: Player; challenger: Player; seconds_left: number };
export type Game = { attempt: number; status: "playing" | "over" | "cleared"; score: number; lives: number; round: Round | null };
export type Rules = { top: number; lives: number; seconds: number; reveal: number; games_per_day: number };
// game: the running one, else today's last
export type State = { day: string; games_played: number; games_left: number; best_today: number | null; game: Game | null; rules: Rules };
// values: the left and the right player's numbers
export type Outcome = { right: boolean; timed_out: boolean; best: Side | "tie"; stat: StatKey; values: [number | null, number | null]; game: Game };
export type Period = "today" | "all";
export type Leader = { place: number; nickname: string; score: number; me: boolean };
// mine: the member's own row when it's below the shown ones
export type Leaderboard = { period: Period; rows: Leader[]; mine: Leader | null };

const BASE = "/games/high-low";

export const fetchState = () => authRequest<State>("GET", `${BASE}/state`);
export const startGame = () => authRequest<Game>("POST", `${BASE}/start`);
export const sendPick = (round: number, side: Side | null) => authRequest<Outcome>("POST", `${BASE}/pick`, { round, side });
// Public; a signed-in member's own row is marked (the session cookie goes along)
export const fetchLeaderboard = (period: Period) => getJson<Leaderboard>(`/api/v1${BASE}/leaderboard?period=${period}`);
