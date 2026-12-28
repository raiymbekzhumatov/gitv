// A page's meta tags with its link preview (preview.server.ts), falling back to the route's generic ones. After
// the first page, navigating in the site skips the server (each route's clientLoader), so titles stay generic then.
import type { MetaDescriptor } from "react-router";

export type PageInfo = { url: string; image: string; title: string | null; description: string | null; missing?: boolean };

// label: what the page is, put after its own title in search results (e.g. "Genshin Abyss Player Stats"), so a
// search for the game or the topic finds it too.
export function previewMeta(info: PageInfo | null | undefined, title: string, description: string, label?: string): MetaDescriptor[] {
  const shown = info?.title ? `${info.title} · ${label ? `${label} · ` : ""}GITV` : title;
  const about = info?.description ?? description;
  const tags: MetaDescriptor[] = [
    { title: shown },
    { name: "description", content: about },
    { property: "og:site_name", content: "GITV" },
    { property: "og:type", content: "website" },
    { property: "og:title", content: info?.title ?? title },
    { property: "og:description", content: about },
    { name: "twitter:card", content: "summary" },
  ];
  if (info) tags.push({ property: "og:url", content: info.url }, { property: "og:image", content: info.image });
  if (info?.missing) tags.push({ name: "robots", content: "noindex" });
  return tags;
}

// A page without a preview of its own: its title and description, and the same for link previews (Discord, Telegram).
// The image needs the site's address, which the root loader gives (preview.server.ts's siteOrigin).
type MetaMatches = readonly ({ id: string; loaderData?: unknown } | undefined)[];
export function siteMeta(matches: MetaMatches, pathname: string, title: string, description: string, ogTitle = title): MetaDescriptor[] {
  const origin = (matches.find((m) => m?.id === "root")?.loaderData as { origin?: string } | undefined)?.origin;
  const tags: MetaDescriptor[] = [
    { title },
    { name: "description", content: description },
    { property: "og:site_name", content: "GITV" },
    { property: "og:type", content: "website" },
    { property: "og:title", content: ogTitle },
    { property: "og:description", content: description },
    { name: "twitter:card", content: "summary" },
  ];
  if (origin) tags.push({ property: "og:url", content: `${origin}${pathname}` }, { property: "og:image", content: `${origin}/apple-touch-icon.png` });
  return tags;
}

// Navigating inside the site: no preview needed, so no trip to the server.
export async function noPreview() {
  return null;
}
