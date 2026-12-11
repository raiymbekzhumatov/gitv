// Stygian Onslaught phases (api/app/routers/stygian.py); data from alioth.wiki, pictures © HoYoverse.

import { getJson } from "../api";
import type { Resistance, Shield, Text } from "../abyss/api";

export type Edge = { icons: string[]; text: string };
export type Boss = {
  id: number; name: string; variant: string; title: string; image: string | null; icon: string | null; level: number | null;
  hp5: number | null; hp6: number | null; resistances: Resistance[][]; shields: Shield[]; advantage: Edge[]; disadvantage: Edge[];
};
export type BossDetail = Boss & { desc: Text; buffs: { name: string; desc: Text }[]; mechanics: { title: Text; lines: Text[] }[] };
export type OnslaughtSummary = {
  id: number; version: string; starts_on: string; ends_on: string; current: boolean; running: boolean; upcoming: boolean;
  hp5: number | null; hp6: number | null; bosses: Boss[];
};
export type OnslaughtDetail = Omit<OnslaughtSummary, "bosses"> & { bosses: BossDetail[] };

export function fetchOnslaughts(signal?: AbortSignal) {
  return getJson<OnslaughtSummary[]>("/api/v1/stygian", { signal });
}

export function fetchOnslaught(id: string, signal?: AbortSignal) {
  return getJson<OnslaughtDetail>(id === "current" ? "/api/v1/stygian/current" : `/api/v1/stygian/${encodeURIComponent(id)}`, {
    signal, notFound: ["This Stygian Onslaught isn't in the archive.", "Такого натиска нет в архиве."],
  });
}
