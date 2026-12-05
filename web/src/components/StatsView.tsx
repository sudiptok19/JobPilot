import { useEffect, useState, type ReactNode } from "react";
import { api, type Stats } from "../api";
import { ALL_STATUSES, ErrorNote, STATUS_LABEL, errorText } from "../ui";

// One series per chart, so one hue (reference sequential blue, step 450).
const BAR = "#257de0";

export default function StatsView({ refreshKey }: { refreshKey: number }) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .stats()
      .then(setStats)
      .catch((e) => setError(errorText(e)));
  }, [refreshKey]);

  if (!stats) return <ErrorNote error={error} />;
  const pipeline = stats.by_status.new + stats.by_status.shortlisted;

  return (
    <section className="space-y-6">
      <h2 className="text-lg font-semibold">Stats</h2>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile label="Applications" value={stats.applied_total} />
        <Tile
          label="Response rate"
          value={`${Math.round(stats.response_rate * 100)}%`}
          note={`${stats.responded} of ${stats.applied_total} answered`}
        />
        <Tile label="Follow-ups due" value={stats.followups_due} />
        <Tile label="Not acted on yet" value={pipeline} note="new + shortlisted" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Applications per week" subtitle="Last 8 weeks, by the week you applied">
          <WeekBars weeks={stats.per_week} />
        </Card>
        <Card title="Funnel" subtitle="How far your applications got">
          <Funnel stages={stats.funnel} />
        </Card>
      </div>
      <Card title="Jobs by status">
        <table className="w-full text-sm">
          <tbody>
            {ALL_STATUSES.map((s) => (
              <tr key={s} className="border-t border-slate-100 first:border-0">
                <td className="py-1.5 text-slate-600">{STATUS_LABEL[s]}</td>
                <td className="py-1.5 text-right tabular-nums">{stats.by_status[s]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </section>
  );
}

function Tile({ label, value, note }: { label: string; value: number | string; note?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-3xl font-semibold tabular-nums">{value}</p>
      {note && <p className="mt-0.5 text-xs text-slate-500">{note}</p>}
    </div>
  );
}

function Card({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <h3 className="font-medium">{title}</h3>
      {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
      <div className="mt-4">{children}</div>
    </div>
  );
}

function shortDate(iso: string): string {
  return new Date(iso + "T00:00:00").toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
  });
}

/** Vertical bars, one per week. Hover (or focus) a column for its value; table toggle below. */
function WeekBars({ weeks }: { weeks: Stats["per_week"] }) {
  const [active, setActive] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const max = Math.max(1, ...weeks.map((w) => w.count));

  if (asTable) {
    return (
      <>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="font-normal">Week of</th>
              <th className="text-right font-normal">Applications</th>
            </tr>
          </thead>
          <tbody>
            {weeks.map((w) => (
              <tr key={w.week_start}>
                <td>{shortDate(w.week_start)}</td>
                <td className="text-right tabular-nums">{w.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <ToggleTable asTable onToggle={() => setAsTable(false)} />
      </>
    );
  }

  return (
    <>
      <div className="relative">
        <div className="flex h-40 items-end gap-2 border-b border-slate-300">
          {weeks.map((w, i) => (
            <div
              key={w.week_start}
              tabIndex={0}
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              className="relative flex h-full flex-1 items-end justify-center outline-none"
              aria-label={`Week of ${shortDate(w.week_start)}: ${w.count} applications`}
            >
              {active === i && (
                <div className="pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded bg-slate-900 px-2 py-1 text-xs text-white">
                  Week of {shortDate(w.week_start)}: <b>{w.count}</b>
                </div>
              )}
              <div
                className="w-full max-w-8 rounded-t"
                style={{
                  height: `${(w.count / max) * 100}%`,
                  minHeight: w.count ? 2 : 0,
                  background: BAR,
                  opacity: active === null || active === i ? 1 : 0.55,
                }}
              />
            </div>
          ))}
        </div>
        <div className="mt-1 flex gap-2 text-[11px] text-slate-500">
          {weeks.map((w, i) => (
            <span key={w.week_start} className="flex-1 text-center">
              {i % 2 === 1 || i === weeks.length - 1 ? shortDate(w.week_start) : ""}
            </span>
          ))}
        </div>
      </div>
      <ToggleTable asTable={false} onToggle={() => setAsTable(true)} />
    </>
  );
}

function ToggleTable({ asTable, onToggle }: { asTable: boolean; onToggle: () => void }) {
  return (
    <button onClick={onToggle} className="mt-3 text-xs text-slate-500 underline">
      {asTable ? "Show as chart" : "Show as table"}
    </button>
  );
}

/** Horizontal bars: each stage as a share of applications, with its count as a label. */
function Funnel({ stages }: { stages: Stats["funnel"] }) {
  const max = Math.max(1, stages[0]?.count ?? 0);
  return (
    <div className="space-y-3">
      {stages.map((s) => (
        <div key={s.stage} className="grid grid-cols-[5.5rem_1fr_3rem] items-center gap-3 text-sm">
          <span className="text-slate-600">{s.stage}</span>
          <div className="h-3 rounded-r bg-slate-100" title={`${s.stage}: ${s.count}`}>
            <div
              className="h-3 rounded-r"
              style={{ width: `${(s.count / max) * 100}%`, background: BAR }}
            />
          </div>
          <span className="text-right tabular-nums text-slate-700">{s.count}</span>
        </div>
      ))}
    </div>
  );
}
