import type { Route } from "./+types/articles.post";
import { ArticlePage } from "../articles/ArticlesPage";
import { metaLang } from "../i18n";
import { noPreview, previewMeta } from "../preview";
import { previewFor, serverJson } from "../preview.server";
import type { Article as Post } from "../articles/api";

// The link preview and the article itself, so the page's first HTML (what search engines read) has its text.
export async function loader({ params, request }: Route.LoaderArgs) {
  const [preview, initial] = await Promise.all([
    previewFor("article", params.articleId, request),
    serverJson<Post>(`/api/v1/articles/${encodeURIComponent(params.articleId)}`),
  ]);
  return { ...preview, initial };
}

export const clientLoader = noPreview;

export function meta({ matches, loaderData }: Route.MetaArgs) {
  const t = (en: string, ru: string) => (metaLang(matches) === "ru" ? ru : en);
  return previewMeta(loaderData, t("Article · GITV", "Статья · GITV"), t("A GITV article.", "Статья GITV."));
}

export default function Article({ loaderData }: Route.ComponentProps) {
  return <ArticlePage initial={loaderData?.initial ?? null} />;
}
