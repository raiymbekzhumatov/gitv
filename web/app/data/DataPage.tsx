// The data page, for admins and super admins: what used to take a command on the server or a change in the code.
// The tab is kept in the address (?tab=), so a link opens the right one.

import { useSearchParams } from "react-router";
import { Navbar } from "../components/Navbar";
import { Brand } from "../components/Brand";
import { STAFF_ROLES } from "../auth/client";
import { useAuth } from "../auth/useCurrentUser";
import { useLang } from "../i18n";
import { PlayersTab } from "./PlayersTab";
import { TournamentsTab } from "./TournamentsTab";
import { OrganizersTab } from "./OrganizersTab";
import { SettingsTab } from "./SettingsTab";
import { ChecksTab, LogTab } from "./ChecksTab";
import "./data.css";

const TABS = [
  { id: "players", label: ["Players", "Игроки"] },
  { id: "tournaments", label: ["Tournaments", "Турниры"] },
  { id: "organizers", label: ["Organizers", "Организаторы"] },
  { id: "settings", label: ["Settings", "Настройки"] },
  { id: "checks", label: ["Challonge check", "Проверка Challonge"] },
  { id: "log", label: ["Log", "Журнал"] },
] as const;
type Tab = (typeof TABS)[number]["id"];

export function DataPage() {
  const { user, ready } = useAuth();
  const staff = Boolean(user && STAFF_ROLES.includes(user.role));
  const { t } = useLang();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((x) => x.id === params.get("tab"))?.id ?? "players") as Tab;

  return (
    <main className="gitv-page">
      <div className="gitv-frame player-frame">
        <Navbar />
        <div className="gitv-content">
          <Brand />
          <div className="player-content match-content">
            {!ready ? null : !staff ? (
              <p className="player-box player-message">{t("Only admins see this page.", "Эта страница только для админов.")}</p>
            ) : (
              <>
                <div className="data-tabs" role="tablist">
                  {TABS.map((x) => (
                    <button key={x.id} type="button" role="tab" aria-selected={tab === x.id} className={`data-tab${tab === x.id ? " is-active" : ""}`}
                      onClick={() => setParams({ tab: x.id }, { replace: true })}>{t(x.label[0], x.label[1])}</button>
                  ))}
                </div>
                {tab === "players" && <PlayersTab />}
                {tab === "tournaments" && <TournamentsTab />}
                {tab === "organizers" && <OrganizersTab />}
                {tab === "settings" && <SettingsTab />}
                {tab === "checks" && <ChecksTab />}
                {tab === "log" && <LogTab />}
              </>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
