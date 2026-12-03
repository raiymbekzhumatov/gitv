import type { Route } from "./+types/data";
import { DataPage } from "../data/DataPage";
import { metaLang } from "../i18n";

export function meta({ matches }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return [{ title: t("Data · GITV", "Данные · GITV") }, { name: "robots", content: "noindex" }];
}

export default function Data() {
  return <DataPage />;
}
