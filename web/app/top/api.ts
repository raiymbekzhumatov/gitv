// A year's best players (api/app/routers/top_players.py): a super admin writes the list and its places and reveals
// them one by one; everyone else gets only the places that are out.

import { getJson } from "../api";
import { authRequest } from "../auth/client";

export type Stat = { value: string; label: string; label_en?: string }; // label_en: the caption in English

export type EntryText = {
  player_id: string | null; player_name: string; verdict: string; stats: Stat[]; body: string;
  up_title: string; up_text: string; down_title: string; down_text: string; note_title: string; note: string;
} & Record<`${TextKey}_en`, string>; // the same texts in English: the site in English shows them, an empty one the Russian

export const TEXT_KEYS = ["verdict", "body", "up_title", "up_text", "down_title", "down_text", "note_title", "note"] as const;
export type TextKey = (typeof TEXT_KEYS)[number];

// publish_at: when it comes (or came) out; null: a draft, which only a super admin sees
export type Entry = EntryText & { place: number; publish_at: string | null; updated_at: string };

// outro: shown after the first place
export type ListText = {
  title: string; lead: string; intro: string; outro: string; size: number;
  title_en: string; lead_en: string; intro_en: string; outro_en: string; // in English; empty: the Russian is shown
};

// editable: a super admin's view, drafts included. next_at: when the next place comes out (not whose it is).
// public: open to readers; false: nobody but a super admin sees the list at all (page, home card, menu)
export type TopList = ListText & { year: number; entries: Entry[]; next_at: string | null; editable: boolean; public: boolean };

export type ListSummary = { year: number; title: string; title_en: string; size: number; revealed: number };

export const TOGETHER = 5; // the top five come out together

// The place's GITV Awards badge (web/public/awards/{year}/topNN.webp, 320x416): a year without badges falls back to
// the plain number (TopBadge hides a picture that doesn't load)
export function badgeUrl(year: number, place: number) {
  return `/awards/${year}/top${String(place).padStart(2, "0")}.webp`;
}

// The podium's colors, as everywhere on the site (1st gold, 2nd silver, 3rd bronze): a class name, or "" past 3rd
export function medal(place: number): string {
  return place === 1 ? " is-gold" : place === 2 ? " is-silver" : place === 3 ? " is-bronze" : "";
}

export function readList(year: string, signal?: AbortSignal) {
  return getJson<TopList>(`/api/v1/top-players/${encodeURIComponent(year)}`, { signal, notFound: ["Nothing here yet.", "Здесь пока ничего нет."] });
}

export function listYears(signal?: AbortSignal) {
  return getJson<ListSummary[]>("/api/v1/top-players", { signal });
}

export function saveList(year: number, data: ListText) {
  return authRequest<TopList>("PUT", `/top-players/${year}`, data);
}

export function saveEntry(year: number, place: number, data: EntryText) {
  return authRequest<TopList>("PUT", `/top-players/${year}/places/${place}`, data);
}

export function deleteEntry(year: number, place: number) {
  return authRequest<TopList>("DELETE", `/top-players/${year}/places/${place}`);
}

// at: an ISO time, or null for now; unpublish: back to drafts
export function publish(year: number, places: number[], at: string | null, unpublish = false) {
  return authRequest<TopList>("POST", `/top-players/${year}/publish`, { places, at, unpublish });
}

// Opens the list to readers, or hides it from everyone but a super admin again
export function setVisibility(year: number, open: boolean) {
  return authRequest<TopList>("POST", `/top-players/${year}/visibility`, { public: open });
}

// The last place at start, a place a day up to the 6th, then the top five together the day after.
export function schedule(year: number, start: string) {
  return authRequest<TopList>("POST", `/top-players/${year}/schedule`, { start });
}

// Players of the site, for tying a place to a player's page: name -> id
export function listPlayers(signal?: AbortSignal) {
  return getJson<{ id: string; name: string; other_names?: string[] }[]>("/api/v1/players", { signal });
}

export const EMPTY_ENTRY: EntryText = {
  player_id: null, player_name: "", verdict: "", stats: [], body: "",
  up_title: "", up_text: "", down_title: "", down_text: "", note_title: "", note: "",
  verdict_en: "", body_en: "", up_title_en: "", up_text_en: "", down_title_en: "", down_text_en: "", note_title_en: "", note_en: "",
};

// A text in the site's language: English when the site is in English and there is an English one, else the Russian
// (or the English when only that was written)
export function inLang(ru: string | undefined, en: string | undefined, lang: string): string {
  return (lang === "en" ? en || ru : ru || en) ?? "";
}

// The home page's card: the newest list with a place out, as everyone sees it (null while none is out)
export type Revealed = { place: number; player_id: string | null; player_name: string; verdict: string; verdict_en: string; publish_at: string };
export type Latest = { year: number; title: string; title_en: string; size: number; places: Revealed[]; next_at: string | null };

export function fetchLatest(signal?: AbortSignal) {
  return getJson<Latest | null>("/api/v1/top-players/latest", { signal });
}

// "1 д 4 ч", "3 ч 12 мин", "45 мин": how long until a moment
export function untilText(iso: string, now: number, t: (en: string, ru: string) => string): string {
  const minutes = Math.max(0, Math.round((new Date(iso).getTime() - now) / 60000));
  const d = Math.floor(minutes / 1440), h = Math.floor((minutes % 1440) / 60), m = minutes % 60;
  if (d) return t(`${d}d ${h}h`, `${d} д ${h} ч`);
  if (h) return t(`${h}h ${m}m`, `${h} ч ${m} мин`);
  return t(`${m}m`, `${m} мин`);
}
