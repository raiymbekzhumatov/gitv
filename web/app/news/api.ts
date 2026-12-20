// Short news of the home page's column (api/app/routers/news.py): read by anyone, written there by writers, event
// organizers and admins, or added by themselves from Abyss Cup's and House of the Hearth's registration posts
// (author_id null, author the channel's name); edited or removed by their author or an admin. Articles are ../articles.
import { getJson } from "../api";
import { authRequest } from "../auth/client";

export type NewsItem = {
  // text: in Russian, text_en: in English; one of them may be empty, then the other is shown in both languages
  id: number; text: string; text_en: string; author: string; author_id: string | null; source_url: string | null; created_at: string;
};

export type NewsText = { text: string; text_en: string };

export const NEWS_MAX = 500; // characters in each language

export function newsText(item: NewsText, lang: string) {
  return lang === "en" ? item.text_en || item.text : item.text || item.text_en;
}

export function listNewsItems(limit: number, before?: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ limit: String(limit) });
  if (before != null) query.set("before", String(before));
  return getJson<NewsItem[]>(`/api/v1/news?${query}`, { signal, failed: ["Couldn't load the news.", "Не удалось загрузить новости."] });
}

export function addNewsItem(texts: NewsText) {
  return authRequest<NewsItem>("POST", "/news", texts);
}

// Its author or an admin changes the texts; it keeps its place and date.
export function editNewsItem(id: number, texts: NewsText) {
  return authRequest<NewsItem>("PATCH", `/news/${id}`, texts);
}

export function deleteNewsItem(id: number) {
  return authRequest<null>("DELETE", `/news/${id}`);
}
