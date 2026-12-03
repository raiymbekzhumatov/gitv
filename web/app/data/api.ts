// The data page's API (admins and super admins; api/app/routers/data_admin.py): everything that used to take a
// command on the server or a change in the code.

import { authRequest } from "../auth/client";

const BASE = "/admin/data";
const enc = encodeURIComponent;
type Done = { message: string };

export type PlayerRow = {
  id: string; name: string; nicknames: string[]; matches: number; last_played: string | null;
  offsite: boolean; merged_into: string | null; renamed: boolean;
};
export type BracketName = { key: string; user_id: string; player: string; created_at: string };
export type Rejection = { name: string; user_id: string; player: string | null; created_at: string };
export type PlayerDetail = PlayerRow & {
  shown_by_hand: string | null; merged_from: PlayerRow[]; merged_into_name: string | null;
  bracket_names: BracketName[]; rejections: Rejection[];
};

export const searchPlayers = (q: string) => authRequest<PlayerRow[]>("GET", `${BASE}/players?q=${enc(q)}`);
export const playerDetail = (id: string) => authRequest<PlayerDetail>("GET", `${BASE}/players/${enc(id)}`);
export const setPlayerName = (id: string, name: string) => authRequest<Done>("PUT", `${BASE}/players/${enc(id)}/name`, { name });
export const resetPlayerName = (id: string) => authRequest<Done>("DELETE", `${BASE}/players/${enc(id)}/name`);
export const mergePlayer = (id: string, into: string) => authRequest<Done>("PUT", `${BASE}/players/${enc(id)}/merge`, { into });
export const unmergePlayer = (id: string) => authRequest<Done>("DELETE", `${BASE}/players/${enc(id)}/merge`);
export const addOffsitePlayer = (name: string, bracket_names: string[]) => authRequest<Done>("POST", `${BASE}/offsite-players`, { name, bracket_names });
export const removeOffsitePlayer = (id: string) => authRequest<Done>("DELETE", `${BASE}/offsite-players/${enc(id)}`);
export const listBracketNames = () => authRequest<BracketName[]>("GET", `${BASE}/bracket-names`);
export const tieBracketName = (name: string, player: string) => authRequest<Done>("POST", `${BASE}/bracket-names`, { name, player });
export const untieBracketName = (key: string) => authRequest<Done>("DELETE", `${BASE}/bracket-names/${enc(key)}`);
export const listRejections = () => authRequest<Rejection[]>("GET", `${BASE}/rejections`);
export const removeRejection = (name: string, userId: string) =>
  authRequest<Done>("DELETE", `${BASE}/rejections?name=${enc(name)}&user_id=${enc(userId)}`);

export type TournamentRow = {
  id: string; title: string; original_title: string | null; matches: number;
  first_match: string | null; last_match: string | null; organizer: string | null; system: string | null;
  major: boolean; major_by_hand: boolean | null; bracket_only: boolean; team: boolean; challonge_url: string | null;
  winner_by_hand: string | null; winner_source: string | null; event: string | null; stage: string | null; position: number | null;
};
export type IgnoredRow = { id: string; title: string | null; created_at: string };

export const listTournaments = () => authRequest<TournamentRow[]>("GET", `${BASE}/tournaments`);
export const renameTournament = (id: string, title: string) => authRequest<Done>("PUT", `${BASE}/tournaments/${enc(id)}/title`, { title });
export const resetTournamentTitle = (id: string) => authRequest<Done>("DELETE", `${BASE}/tournaments/${enc(id)}/title`);
export const setMajor = (id: string, major: boolean | null) => authRequest<Done>("PUT", `${BASE}/tournaments/${enc(id)}/major`, { major });
export const setTeam = (id: string, team: boolean) => authRequest<Done>("PUT", `${BASE}/tournaments/${enc(id)}/team`, { team });
export const setWinner = (id: string, player: string, source: string) =>
  authRequest<Done>("PUT", `${BASE}/tournaments/${enc(id)}/winner`, { player, source: source || null });
export const removeWinner = (id: string) => authRequest<Done>("DELETE", `${BASE}/tournaments/${enc(id)}/winner`);
export const setChallonge = (id: string, url: string) => authRequest<Done>("PUT", `${BASE}/tournaments/${enc(id)}/challonge`, { url: url || null });
export const setEvent = (event: string, stages: { tournament: string; stage: string | null }[]) =>
  authRequest<Done>("PUT", `${BASE}/events`, { event, stages });
export const leaveEvent = (id: string) => authRequest<Done>("DELETE", `${BASE}/tournaments/${enc(id)}/event`);
export const deleteTournament = (id: string) => authRequest<Done>("DELETE", `${BASE}/tournaments/${enc(id)}`);
export const listIgnored = () => authRequest<IgnoredRow[]>("GET", `${BASE}/ignored`);
export const restoreTournament = (id: string) => authRequest<Done>("DELETE", `${BASE}/ignored/${enc(id)}`);
export type NewChallongeTournament = {
  url: string; title: string; organizer: string | null; started: string | null; ended: string | null; team: boolean; major: boolean;
};
export const addChallongeTournament = (data: NewChallongeTournament) => authRequest<Done>("POST", `${BASE}/challonge-tournaments`, data);

export type OrganizerRow = {
  id: string; site_name: string | null; shown: string; name_by_hand: string | null;
  into_id: string | null; into_name: string | null; tournaments: number;
};
export const listDataOrganizers = () => authRequest<OrganizerRow[]>("GET", `${BASE}/organizers`);
// name / into: "" removes it, null leaves it as it is
export const setOrganizer = (id: string, name: string | null, into: string | null) =>
  authRequest<Done>("PUT", `${BASE}/organizers/${enc(id)}`, { name, into });
export const resetOrganizer = (id: string) => authRequest<Done>("DELETE", `${BASE}/organizers/${enc(id)}`);

export type SettingKind = "map" | "weights" | "list" | "text";
export type Setting = {
  key: string; kind: SettingKind; label: [string, string]; hint: [string, string];
  key_label: [string, string]; value_label: [string, string];
  value: unknown; default: unknown; changed: boolean; updated_by: string | null; updated_at: string | null;
};
export const listSettings = () => authRequest<Setting[]>("GET", `${BASE}/settings`);
export const saveSetting = (key: string, value: unknown) => authRequest<Done>("PUT", `${BASE}/settings/${enc(key)}`, { value });
export const resetSetting = (key: string) => authRequest<Done>("DELETE", `${BASE}/settings/${enc(key)}`);

export type CheckIssue = { tournament_id: string; tournament: string; kind: string; label: string; details: string; match_id: string | null };
export const challongeIssues = () => authRequest<CheckIssue[]>("GET", `${BASE}/checks/challonge`);

export type LogRow = { id: number; actor: string; action: string; summary: string; created_at: string };
export const changeLog = () => authRequest<LogRow[]>("GET", `${BASE}/log`);
