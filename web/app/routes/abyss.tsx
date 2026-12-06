import type { Route } from "./+types/abyss";
import { AbyssPage } from "../abyss/AbyssPages";
import { metaLang } from "../i18n";
import { API } from "../preview.server";
import type { PhaseDetail, PhaseSummary } from "../abyss/api";

export function meta({ matches }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return [
    { title: t("Spiral Abyss · GITV", "Витая Бездна · GITV") },
    { name: "description", content: t("The Spiral Abyss floor 12 now and in every phase: enemies, HP, moon blessings and the tournaments played on it.", "12 этаж Витой Бездны сейчас и во всех сезонах: враги, HP, благословения луны и турниры на нём.") },
  ];
}

// What /abyss needs is asked for here, on the server, so the first render has the phase and the archive on screen
// instead of "Loading the Abyss…". The API is reached by its absolute address (preview.server.ts's API),
// because the browser-side fetches use paths that only work in a browser.
export type AbyssInitial = { phase: PhaseDetail | null; phases: PhaseSummary[] | null };

export async function loader({ request }: Route.LoaderArgs): Promise<AbyssInitial> {
  try {
    const [phase, phases] = await Promise.all([
      fetch(`${API}/api/v1/abyss/current`, { signal: AbortSignal.timeout(2000) }),
      fetch(`${API}/api/v1/abyss`, { signal: AbortSignal.timeout(2000) }),
    ]);
    return {
      phase: phase.ok ? ((await phase.json()) as PhaseDetail | null) : null,
      phases: phases.ok ? ((await phases.json()) as PhaseSummary[] | null) : null,
    };
  } catch {
    // The API slow or down: the page still renders, and shows its Loading until its own fetches answer.
    return { phase: null, phases: null };
  }
}

export default function Abyss({ loaderData }: Route.ComponentProps) {
  return <AbyssPage initial={loaderData} />;
}
