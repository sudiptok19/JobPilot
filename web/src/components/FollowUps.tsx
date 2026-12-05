import { useEffect, useState } from "react";
import { api, type Job, type JobStatus } from "../api";
import { Button, Empty, ErrorNote, daysAgo, errorText } from "../ui";

interface Props {
  refreshKey: number;
  onOpen: (id: number) => void;
  onChanged: () => void;
}

/** Applied more than a week ago and still no answer: nudge the recruiter or move on. */
export default function FollowUps({ refreshKey, onOpen, onChanged }: Props) {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .followups(7)
      .then(setJobs)
      .catch((e) => setError(errorText(e)));
  }, [refreshKey]);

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
      <div>
        <h2 className="text-lg font-semibold">Follow-ups</h2>
        <p className="text-sm text-slate-500">
          Applied more than 7 days ago with no update. Send a short note, or record what happened.
        </p>
      </div>
      <ErrorNote error={error} />
      {jobs?.length === 0 && <Empty>No follow-ups due. Nice.</Empty>}
      <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
        {jobs?.map((job) => (
          <li key={job.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <div className="min-w-0 flex-1">
              <button onClick={() => onOpen(job.id)} className="font-medium hover:underline">
                {job.title}
              </button>
              <p className="text-sm text-slate-600">
                {job.company} · applied {daysAgo(job.applied_at)} days ago
                {job.notes && ` · ${job.notes}`}
              </p>
            </div>
            <Button onClick={() => move(job, "oa")}>Got an OA</Button>
            <Button onClick={() => move(job, "interview")}>Interview</Button>
            <Button variant="danger" onClick={() => move(job, "rejected")}>
              Rejected
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
