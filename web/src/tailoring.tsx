// Tailoring takes a minute or two on the free tier, so its state lives above the views:
// start it from "Next up", open the drawer, and the progress and result are still there.
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { api, type TailorResult } from "./api";
import { errorText } from "./ui";

interface TailorState {
  running: Set<number>;
  results: Record<number, TailorResult & { at: number }>;
  errors: Record<number, string>;
  start: (jobId: number) => Promise<void>;
}

const TailorContext = createContext<TailorState | null>(null);

export function TailorProvider({
  children,
  onDone,
}: {
  children: ReactNode;
  onDone: () => void;
}) {
  const [running, setRunning] = useState<Set<number>>(new Set());
  const [results, setResults] = useState<Record<number, TailorResult & { at: number }>>({});
  const [errors, setErrors] = useState<Record<number, string>>({});

  const start = useCallback(
    async (jobId: number) => {
      setRunning((s) => new Set(s).add(jobId));
      setErrors((e) => {
        const next = { ...e };
        delete next[jobId];
        return next;
      });
      try {
        const result = await api.tailor(jobId);
        setResults((r) => ({ ...r, [jobId]: { ...result, at: Date.now() } }));
        onDone();
      } catch (error) {
        setErrors((e) => ({ ...e, [jobId]: errorText(error) }));
      } finally {
        setRunning((s) => {
          const next = new Set(s);
          next.delete(jobId);
          return next;
        });
      }
    },
    [onDone],
  );

  const value = useMemo(() => ({ running, results, errors, start }), [running, results, errors, start]);
  return <TailorContext.Provider value={value}>{children}</TailorContext.Provider>;
}

export function useTailor(): TailorState {
  const state = useContext(TailorContext);
  if (!state) throw new Error("useTailor needs a TailorProvider");
  return state;
}
