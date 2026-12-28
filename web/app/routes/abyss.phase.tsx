import type { Route } from "./+types/abyss.phase";
import { AbyssPhasePage } from "../abyss/AbyssPages";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { pageData, previewFor } from "../preview.server";

export async function loader({ params, request }: Route.LoaderArgs) {
  return pageData(await previewFor("abyss", params.phaseId, request));
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Spiral Abyss Phase · GITV", "Сезон Витой Бездны Genshin · GITV"), t("Genshin Impact Spiral Abyss floor 12: enemies, HP, blessing and tournament stats.", "Витая Бездна Genshin Impact, 12 этаж: враги, HP, благословение и статистика турниров."), "Genshin Impact");
}

export default function AbyssPhase({ params }: Route.ComponentProps) {
  return <AbyssPhasePage phaseId={params.phaseId} />;
}
