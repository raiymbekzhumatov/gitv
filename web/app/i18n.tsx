// Site language: English or Russian. Until someone chooses in the navbar it follows their browser's first language;
// the choice is kept in a cookie and wins from then on, and either way the server renders the right one straight away.
// Strings sit where they're used as t("English", "Русский") pairs.

import { createContext, useCallback, useContext, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { useRevalidator } from "react-router";

export type Lang = "en" | "ru";
export const LANGS: Lang[] = ["en", "ru"];
const COOKIE = "gitv-lang";

// The same rule as the API's errors (api/app/messages.py, request_lang).
export function requestLang(request: Request): Lang {
  const chosen = /(?:^|;\s*)gitv-lang=(en|ru)\b/.exec(request.headers.get("Cookie") ?? "");
  if (chosen) return chosen[1] as Lang;
  return /^\s*ru\b/i.test(request.headers.get("Accept-Language") ?? "") ? "ru" : "en";
}

// The server doesn't know the visitor's time zone, and the browser's first render must repeat the server's text exactly
// (React error 418 otherwise): both write times in this zone, and right after that the page turns to the visitor's own.
const FIRST_RENDER_ZONE = "Europe/Moscow";
const never = () => () => {};
const DAY_ONLY = /^\d{4}-\d{2}-\d{2}$/;

// timeZone: for every toLocale*String of a time; undefined is the visitor's own.
type LangState = { lang: Lang; setLang: (lang: Lang) => void; timeZone?: string };
const LangContext = createContext<LangState>({ lang: "en", setLang: () => {} });

export function LangProvider({ initial, children }: { initial: Lang; children: ReactNode }) {
  const [lang, setState] = useState<Lang>(initial);
  const setLang = useCallback((next: Lang) => {
    document.cookie = `${COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
    document.documentElement.lang = next;
    setState(next);
  }, []);
  const timeZone = useSyncExternalStore<string | undefined>(never, () => undefined, () => FIRST_RENDER_ZONE);
  const value = useMemo(() => ({ lang, setLang, timeZone }), [lang, setLang, timeZone]);
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

// Russian plural forms: one (1, 21), few (2-4, 22-24), many (0, 5-20, 25-30).
function ruForm(n: number) {
  const mod10 = n % 10, mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return 0;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 1;
  return 2;
}

export function useLang() {
  const { lang, setLang, timeZone } = useContext(LangContext);
  return useMemo(() => {
    const ru = lang === "ru";
    return {
      lang,
      setLang,
      locale: ru ? "ru-RU" : "en-GB",
      timeZone,
      t: (en: string, russian: string) => (ru ? russian : en),
      // "3 matches" / "3 матча": English one/other, Russian one/few/many.
      count: (n: number, en: [string, string], russian: [string, string, string]) =>
        `${n} ${ru ? russian[ruForm(n)] : en[n === 1 ? 0 : 1]}`,
      // A day without a time is that day everywhere (new Date reads it as midnight UTC).
      date: (value: string | null | undefined) =>
        value
          ? new Date(value).toLocaleDateString(ru ? "ru-RU" : "en-GB", {
              day: "2-digit", month: "2-digit", year: "numeric", timeZone: DAY_ONLY.test(value) ? "UTC" : timeZone,
            })
          : "—",
      // Characters and weapons carry both names; the API's `name` is English.
      name: (item: { name: string; name_ru?: string | null }) => (ru && item.name_ru ? item.name_ru : item.name),
    };
  }, [lang, setLang, timeZone]);
}

export function LangSwitch() {
  const { lang, setLang, t } = useLang();
  // Re-running the root loader picks up the new cookie, so tab titles (route meta) switch too.
  const revalidator = useRevalidator();
  return (
    <span className="gitv-lang" role="group" aria-label={t("Language", "Язык")}>
      {LANGS.map((l) => (
        <button type="button" key={l} className={`gitv-lang-option${lang === l ? " is-active" : ""}`} aria-pressed={lang === l} onClick={() => { setLang(l); revalidator.revalidate(); }}>
          {l.toUpperCase()}
        </button>
      ))}
    </span>
  );
}

// For route meta(): the language from the root loader, since hooks aren't available there.
export function metaLang(matches: readonly ({ id: string; loaderData?: unknown } | undefined)[]): Lang {
  const root = matches.find((m) => m?.id === "root")?.loaderData as { lang?: Lang } | undefined;
  return root?.lang ?? "en";
}
