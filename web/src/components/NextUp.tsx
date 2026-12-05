import { useEffect, useState } from "react";
import { api, fileUrl, type Job, type JobStatus } from "../api";
import { useTailor } from "../tailoring";
import { Button, Empty, ErrorNote, LinkButton, ScoreBadge, StatusPill, ago, errorText } from "../ui";

interface Props {
  refreshKey: number;
  onOpen: (id: number) => void;
  onChanged: () => void;
}

/** Best-fitting jobs you haven't acted on: tailor, open the posting, mark applied. */
export default function NextUp({ refreshKey, onOpen, onChanged }: Props) {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [total, setTotal] = useState(0);
  const [showIneligible, setShowIneligible] = useState(false);
  const [lastDay, setLastDay] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .jobs({
        status: ["new", "shortlisted"],
        eligible: showIneligible ? undefined : true,
        posted_within_hours: lastDay ? 24 : undefined,
        sort: "score",
        limit: 25,
      })
      .then((page) => {
        setJobs(page.items);
        setTotal(page.total);
        setError(null);
      })
      .catch((e) => setError(errorText(e)));
  }, [refreshKey, showIneligible, lastDay]);

  const move = async (job: Job, status: JobStatus) => {
    try {
      await api.update(job.id, { status });
      onChanged();
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Next up</h2>
          <p className="text-sm text-slate-500">
            {total} job{total === 1 ? "" : "s"} you haven't acted on, best fit first. Scores
            come from <code className="text-xs">jobpilot score</code>.
          </p>
        </div>
        <div className="flex flex-col gap-1">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input
              type="checkbox"
              checked={lastDay}
              onChange={(e) => setLastDay(e.target.checked)}
            />
            Posted in the last 24 hours
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input
              type="checkbox"
              checked={showIneligible}
              onChange={(e) => setShowIneligible(e.target.checked)}
            />
            Show jobs I'm not eligible for
          </label>
        </div>
      </div>
      <ErrorNote error={error} />
      {jobs?.length === 0 && (
        <Empty>
          Nothing here yet. Collect and score jobs (<code>jobpilot collect</code>, then{" "}
          <code>jobpilot score</code>), or paste a job description in “Add a job”.
          {!showIneligible && " Jobs you're not eligible for are hidden."}
          {lastDay && " Only jobs posted in the last 24 hours are shown."}
        </Empty>
      )}
      <ul className="space-y-2">
        {jobs?.map((job) => (
          <JobRow key={job.id} job={job} onOpen={onOpen} onMove={move} />
        ))}
      </ul>
    </section>
  );
}

function JobRow({
  job,
  onOpen,
  onMove,
}: {
  job: Job;
  onOpen: (id: number) => void;
  onMove: (job: Job, status: JobStatus) => void;
}) {
  const tailor = useTailor();
  const running = tailor.running.has(job.id);
  const pdf = tailor.results[job.id]?.pdf_url ?? job.resume_url;
  const failed = tailor.errors[job.id];

  return (
    <li className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex gap-4">
        <ScoreBadge score={job.score} eligible={job.eligible} />
        <div className="min-w-0 flex-1">
          <button
            onClick={() => onOpen(job.id)}
            className="text-left font-medium text-slate-900 hover:underline"
          >
            {job.title}
          </button>
          <p className="text-sm text-slate-600">
            {job.company} · {job.location ?? "location not given"} · posted {ago(job.posted_at)}{" "}
            {job.status !== "new" && <StatusPill status={job.status} />}
          </p>
          {job.score_why && <p className="mt-1 text-sm text-slate-500">{job.score_why}</p>}
          {failed && <p className="mt-1 text-sm text-red-700">Tailoring failed: {failed}</p>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-2 pl-16">
        {pdf ? (
          <LinkButton href={fileUrl(pdf)}>Open tailored PDF</LinkButton>
        ) : (
          <Button variant="primary" disabled={running} onClick={() => tailor.start(job.id)}>
            {running ? "Tailoring… (about a minute)" : "Tailor resume"}
          </Button>
        )}
        {!job.url.startsWith("manual:") && <LinkButton href={job.url}>Open job page</LinkButton>}
        <Button onClick={() => onMove(job, "applied")}>Mark applied</Button>
        {job.status === "new" && (
          <Button variant="ghost" onClick={() => onMove(job, "shortlisted")}>
            Shortlist
          </Button>
        )}
        <Button variant="ghost" onClick={() => onMove(job, "skipped")}>
          Skip
        </Button>
      </div>
    </li>
  );
}
