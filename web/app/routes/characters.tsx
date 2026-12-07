import type { Route } from "./+types/characters";
import { CharactersPage } from "../character/CharactersPage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";
import { API } from "../preview.server";
import { filterQuery, type CharacterTable, type TableFilters } from "../character/api";

// The slider's bounds: C0 to C6. Anything that is not a whole number inside 0..6 (a missing parameter, an
// empty one, a decimal, a value past C6) falls back to the number given, the same as the page's own slider.
function clamp(value: string | null, fallback: number) {
  const parsed = Number(value);
  return value !== null && value !== "" && Number.isInteger(parsed) && parsed >= 0 && parsed <= 6 ? parsed : fallback;
}

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Genshin Abyss Character Pick, Ban & Win Rates · GITV", "Пикрейт, банрейт и винрейт персонажей Genshin · GITV"),
    t("Pick, ban and win rates of every Genshin Impact character in Spiral Abyss tournaments, with constellations and the players who use them.", "Пикрейт, банрейт и винрейт всех персонажей Genshin Impact в турнирах по Витой Бездне: созвездия и игроки, которые их берут."),
  );
}

// The table the page needs is asked for here, on the server, so the first render has the characters on screen
// instead of "Loading characters…". The API is reached by its absolute address (preview.server.ts's API), because
// the browser-side fetchCharacterTable uses a path that only works in a browser. The constellation range is read
// here too, so the server-side table matches the one the page would ask for: a narrowed range (cmin/cmax) is
// sent as cons_min/cons_max, a full C0–C6 range is left out.
export async function loader({ request }: Route.LoaderArgs): Promise<CharacterTable | null> {
  const url = new URL(request.url);
  const scope = url.searchParams.get("major") === "1" ? "major" : "all";
  const prizeParam = url.searchParams.get("prize");
  const prize: TableFilters["prize"] =
    prizeParam === "versus" ? "versus" : prizeParam === "players" || prizeParam === "1" ? "players" : "";
  const since = /^\d{4}-\d{2}-\d{2}$/.test(url.searchParams.get("since") ?? "") ? url.searchParams.get("since")! : undefined;
  const until = /^\d{4}-\d{2}-\d{2}$/.test(url.searchParams.get("until") ?? "") ? url.searchParams.get("until")! : undefined;
  const abyss = (url.searchParams.get("abyss") ?? "").split(",").filter((id) => /^\d+$/.test(id));
  const exclude = (url.searchParams.get("exclude") ?? "").split(",").filter(Boolean);
  const consMin = clamp(url.searchParams.get("cmin"), 0);
  const consMax = Math.max(consMin, clamp(url.searchParams.get("cmax"), 6));
  const consFiltered = consMin !== 0 || consMax !== 6;
  const options: TableFilters = { scope, since, until, abyss, exclude, prize, constellations: consFiltered ? [consMin, consMax] : undefined };
  try {
    const response = await fetch(`${API}/api/v1/characters?${filterQuery(options)}`, { signal: AbortSignal.timeout(2000) });
    return response.ok ? ((await response.json()) as CharacterTable | null) : null;
  } catch {
    // The API slow or down: the page still renders, and shows its Loading until its own fetch answers.
    return null;
  }
}

export default function Characters({ loaderData }: Route.ComponentProps) {
  return <CharactersPage initial={loaderData} />;
}
