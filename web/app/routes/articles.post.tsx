import type { Route } from "./+types/articles.post";
import { ArticlePage } from "../articles/ArticlesPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { pageData, previewFor, serverAnswer } from "../preview.server";
import type { Article as Post } from "../articles/api";

// The link preview and the article itself, so the page's first HTML (what search engines read) has its text.
export async function loader({ params, request }: Route.LoaderArgs) {
  const [preview, answer] = await Promise.all([
    previewFor("article", params.articleId, request),
    serverAnswer<Post>(`/api/v1/articles/${encodeURIComponent(params.articleId)}`),
  ]);
  return pageData({ ...preview, initial: answer.initial, missing: preview.missing && answer.missing });
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Genshin Impact Article · GITV", "Статья по Genshin Impact · GITV"), t("A GITV article about Genshin Impact Spiral Abyss.", "Статья GITV о Витой Бездне Genshin Impact."), "Genshin Impact");
}

export default function Article({ loaderData }: Route.ComponentProps) {
  return <ArticlePage initial={loaderData?.initial ?? null} />;
}
