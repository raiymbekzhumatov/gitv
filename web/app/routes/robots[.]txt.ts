// /robots.txt: everything but the account pages, and where the sitemap is. The public API stays open: Google renders
// the pages with their scripts, and a blocked /api/v1 would leave the home page's cards empty in what it indexes.
import type { Route } from "./+types/robots[.]txt";
import { siteOrigin } from "../preview.server";

export function loader({ request }: Route.LoaderArgs) {
  const lines = [
    "User-agent: *",
    "Allow: /api/v1/",
    "Disallow: /profile",
    "Disallow: /login",
    "Disallow: /auth/",
    "Disallow: /analytics",
    "Disallow: /api/",
    `Sitemap: ${siteOrigin(request)}/sitemap.xml`,
  ];
  return new Response(lines.join("\n") + "\n", { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
