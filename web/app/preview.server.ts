// Link previews (Discord, Telegram, search engines) for pages that load their data in the browser: the page's
// server loader asks the API for its title and description (api/app/routers/preview.py). Server only.
import { data as respond } from "react-router";
import { requestLang } from "./i18n";
import type { PageInfo } from "./preview";

// Where the web server reaches the API: the same machine by default (see the README's deployment notes).
export const API = process.env.API_URL ?? "http://127.0.0.1:8000";

// The site's own address as the visitor sees it (behind a proxy: its forwarded scheme and host).
export function siteOrigin(request: Request) {
  const url = new URL(request.url);
  const scheme = request.headers.get("x-forwarded-proto") ?? url.protocol.replace(":", "");
  return `${scheme}://${request.headers.get("x-forwarded-host") ?? url.host}`;
}

export async function previewFor(kind: string, id: string | undefined, request: Request): Promise<PageInfo> {
  const url = new URL(request.url);
  const origin = siteOrigin(request);
  const page = { url: `${origin}${url.pathname}`, image: `${origin}/apple-touch-icon.png` };
  if (!id) return { ...page, title: null, description: null };
  try {
    const query = new URLSearchParams({ kind, id, lang: requestLang(request) });
    const response = await fetch(`${API}/api/v1/preview?${query}`, { signal: AbortSignal.timeout(2000) });
    const data = response.ok ? ((await response.json()) as { title: string; description: string } | null) : null;
    // The API answers null when there's no such page; an error of its own says nothing about the page.
    return { ...page, title: data?.title ?? null, description: data?.description ?? null, missing: response.ok && data === null };
  } catch {
    // The API slow or down: the page still renders, with its generic title.
    return { ...page, title: null, description: null };
  }
}

// A public API answer for the page's first render, asked for on the server so search engines and the first paint
// see the data instead of "Loading…"; null when the API is slow, down or says no (the page then fetches it itself).
export async function serverJson<T>(path: string): Promise<T | null> {
  return (await serverAnswer<T>(path)).initial;
}

// The same, telling "there's no such thing" (a 404, or a 422: an address that can't be one) from the API being slow or down.
export async function serverAnswer<T>(path: string): Promise<{ initial: T | null; missing: boolean }> {
  try {
    const response = await fetch(`${API}${path}`, { signal: AbortSignal.timeout(2000) });
    return { initial: response.ok ? ((await response.json()) as T) : null, missing: response.status === 404 || response.status === 422 };
  } catch {
    return { initial: null, missing: false };
  }
}

// What a page's loader returns: with a 404 status when there's nothing at its address, so search engines don't keep
// an empty page. The page still renders and says so itself (or shows a draft to those who may see it).
export function pageData<T extends { missing?: boolean }>(page: T) {
  return respond(page, { status: page.missing ? 404 : 200 });
}
