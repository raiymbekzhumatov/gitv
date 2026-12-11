import type { Route } from "./+types/stygian";
import { StygianPage } from "../stygian/StygianPages";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";
import { API } from "../preview.server";
import type { OnslaughtDetail, OnslaughtSummary } from "../stygian/api";

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Genshin Stygian Onslaught: Bosses, HP & Mechanics · GITV", "Стигийский натиск Genshin: боссы, HP, механики · GITV"),
    t("Genshin Impact Stygian Onslaught now and in every version: the three bosses, their HP on difficulty 5 and 6, resistances and mechanics.", "Стигийский натиск Genshin Impact сейчас и во всех версиях: три босса, их HP на 5 и 6 сложности, сопротивления и механики."),
  );
}

// Asked for on the server, like /abyss, so the first render has the Onslaught on screen.
export type StygianInitial = { phase: OnslaughtDetail | null; phases: OnslaughtSummary[] | null };

export async function loader(): Promise<StygianInitial> {
  try {
    const [phase, phases] = await Promise.all([
      fetch(`${API}/api/v1/stygian/current`, { signal: AbortSignal.timeout(2000) }),
      fetch(`${API}/api/v1/stygian`, { signal: AbortSignal.timeout(2000) }),
    ]);
    return {
      phase: phase.ok ? ((await phase.json()) as OnslaughtDetail | null) : null,
      phases: phases.ok ? ((await phases.json()) as OnslaughtSummary[] | null) : null,
    };
  } catch {
    return { phase: null, phases: null };
  }
}

export default function Stygian({ loaderData }: Route.ComponentProps) {
  return <StygianPage initial={loaderData} />;
}
