import { useCallback, useState } from "react";
import Board from "./components/Board";
import FollowUps from "./components/FollowUps";
import JobDrawer from "./components/JobDrawer";
import NextUp from "./components/NextUp";
import PasteJd from "./components/PasteJd";
import StatsView from "./components/StatsView";
import { TailorProvider } from "./tailoring";

const TABS = [
  { id: "next", label: "Next up" },
  { id: "board", label: "Applications" },
  { id: "followups", label: "Follow-ups" },
  { id: "stats", label: "Stats" },
  { id: "add", label: "Add a job" },
] as const;

type Tab = (typeof TABS)[number]["id"];

export default function App() {
  const [tab, setTab] = useState<Tab>("next");
  const [openJob, setOpenJob] = useState<number | null>(null);
  // Bumped after any change so every view re-fetches what it shows.
  const [refreshKey, setRefreshKey] = useState(0);
  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);
  const view = { refreshKey, onOpen: setOpenJob, onChanged: refresh };

  return (
    <TailorProvider onDone={refresh}>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-6 px-6 py-3">
          <h1 className="text-lg font-bold tracking-tight">JobPilot</h1>
          <nav className="flex flex-wrap gap-1">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                aria-current={tab === t.id ? "page" : undefined}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                  tab === t.id ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-6 py-6">
        {tab === "next" && <NextUp {...view} />}
        {tab === "board" && <Board {...view} />}
        {tab === "followups" && <FollowUps {...view} />}
        {tab === "stats" && <StatsView refreshKey={refreshKey} />}
        {tab === "add" && (
          <PasteJd
            onAdded={(id) => {
              refresh();
              setOpenJob(id);
            }}
          />
        )}
      </main>
      {openJob !== null && (
        <JobDrawer
          jobId={openJob}
          refreshKey={refreshKey}
          onClose={() => setOpenJob(null)}
          onChanged={refresh}
        />
      )}
    </TailorProvider>
  );
}
