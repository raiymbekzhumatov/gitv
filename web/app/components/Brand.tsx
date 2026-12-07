import { Link } from "react-router";
import { useLang } from "../i18n";
import "./brand.css";

// The site header: logo + wordmark, linking home. Shared by every page. On the home page (home) the wordmark is the
// page's heading, with a line saying what the site is: search engines read it as what the page is about.
export function Brand({ home = false }: { home?: boolean }) {
  const { t } = useLang();
  return (
    <header className="gitv-brand">
      <Link to="/">
        <img src="/Logo-116.jpg" alt="" className="gitv-mark" width={58} height={58} />
        {home ? (
          <h1 className="gitv-brand-name">
            GITV{" "}
            <span className="gitv-brand-tagline">{t("Genshin Impact Spiral Abyss tournaments & stats", "Турниры и статистика Витой Бездны Genshin Impact")}</span>
          </h1>
        ) : (
          <span>GITV</span>
        )}
      </Link>
    </header>
  );
}
