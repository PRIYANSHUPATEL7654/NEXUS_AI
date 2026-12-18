import { useEffect, useState } from "react";

import { useAuth } from "./auth/AuthContext";
import { Shell } from "./components/Shell";
import { routeFromHash, type RouteKey } from "./lib/route";
import { DashboardPage } from "./pages/DashboardPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { LearnPage } from "./pages/LearnPage";
import { LoginPage } from "./pages/LoginPage";
import { MoneyPage } from "./pages/MoneyPage";
import { AssistantPage } from "./pages/AssistantPage";
import { ProfilePage } from "./pages/ProfilePage";
import { SearchPage } from "./pages/SearchPage";
import { WorkPage } from "./pages/WorkPage";

export default function App() {
  const { user, loading } = useAuth();
  const [route, setRoute] = useState<RouteKey>(() => routeFromHash(window.location.hash) ?? "dashboard");

  useEffect(() => {
    if (!window.location.hash) window.location.hash = "#/dashboard";
    // A new page starts at the top; without this it opened at the old page's scroll position.
    const handler = () => setRoute((current) => {
      const next = routeFromHash(window.location.hash) ?? current;
      if (next !== current) window.scrollTo({ top: 0 });
      return next;
    });
    window.addEventListener("hashchange", handler);
    return () => window.removeEventListener("hashchange", handler);
  }, []);

  if (loading) return <main className="splash"><span className="brand-mark large">N</span><p>Opening NEXUS AI…</p></main>;
  if (!user) return <LoginPage />;

  let page = <DashboardPage />;
  if (route === "profile") page = <ProfilePage />;
  else if (route === "search") page = <SearchPage />;
  else if (route === "knowledge") page = <KnowledgePage />;
  else if (route === "learn") page = <LearnPage />;
  else if (route === "money") page = <MoneyPage />;
  else if (route === "work") page = <WorkPage />;
  else if (route === "intelligence") page = <AssistantPage />;

  return <Shell route={route}>{page}</Shell>;
}
