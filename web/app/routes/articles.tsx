import type { Route } from "./+types/articles";
import { ArticlesListPage } from "../articles/ArticlesPage";
import { metaLang } from "../i18n";
import { siteMeta } from "../preview";

export function meta({ matches, location }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return siteMeta(
    matches,
    location.pathname,
    t("Genshin Impact Abyss Guides & Research · GITV", "Гайды и исследования по Бездне Genshin Impact · GITV"),
    t("Guides and research about Genshin Impact Spiral Abyss and competitive play: mechanics, frame rate, teams.", "Гайды и исследования по Витой Бездне Genshin Impact и соревновательной игре: механики, частота кадров, отряды."),
  );
}

export default function Articles() {
  return <ArticlesListPage />;
}
