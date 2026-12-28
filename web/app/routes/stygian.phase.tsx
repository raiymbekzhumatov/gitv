import type { Route } from "./+types/stygian.phase";
import { StygianPhasePage } from "../stygian/StygianPages";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { pageData, previewFor } from "../preview.server";

export async function loader({ params, request }: Route.LoaderArgs) {
  return pageData(await previewFor("stygian", params.phaseId, request));
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Stygian Onslaught · GITV", "Мрачный натиск Genshin · GITV"), t("Genshin Impact Stygian Onslaught: bosses, HP and mechanics.", "Мрачный натиск Genshin Impact: боссы, HP и механики."), "Genshin Impact");
}

export default function StygianPhase({ params }: Route.ComponentProps) {
  return <StygianPhasePage phaseId={params.phaseId} />;
}
