import { useEffect, useState, type DragEvent } from "react";
import { api, type Job, type JobStatus } from "../api";
import { ErrorNote, STATUS_LABEL, ScoreBadge, ago, errorText } from "../ui";

const COLUMNS: JobStatus[] = ["shortlisted", "applied", "oa", "interview", "offer", "rejected"];

interface Props {
  refreshKey: number;
  onOpen: (id: number) => void;
  onChanged: () => void;
}

/** Kanban of your applications. Drag a card to change its status. */
export default function Board({ refreshKey, onOpen, onChanged }: Props) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [dragOver, setDragOver] = useState<JobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .jobs({ status: COLUMNS, sort: "applied", limit: 500 })
      .then((page) => setJobs(page.items))
      .catch((e) => setError(errorText(e)));
  }, [refreshKey]);

  const drop = async (event: DragEvent, status: JobStatus) => {
    event.preventDefault();
    setDragOver(null);
    const id = Number(event.dataTransfer.getData("text/plain"));
    const job = jobs.find((j) => j.id === id);
    if (!job || job.status === status) return;
    setJobs((all) => all.map((j) => (j.id === id ? { ...j, status } : j))); // optimistic
    try {
      const updated = await api.update(id, { status });
      setJobs((all) => all.map((j) => (j.id === id ? updated : j)));
      onChanged();
    } catch (e) {
      setJobs((all) => all.map((j) => (j.id === id ? job : j)));
      setError(errorText(e));
    }
  };

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold">Applications</h2>
        <p className="text-sm text-slate-500">
          Drag a card to change its status. Moving a job to Applied records today's date.
        </p>
      </div>
      <ErrorNote error={error} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {COLUMNS.map((status) => {
          const cards = jobs.filter((j) => j.status === status);
          return (
            <div
              key={status}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(status);
              }}
              onDragLeave={() => setDragOver((s) => (s === status ? null : s))}
              onDrop={(e) => drop(e, status)}
              className={`min-h-64 rounded-lg p-2 transition-colors ${
                dragOver === status ? "bg-blue-50 ring-2 ring-blue-300" : "bg-slate-100"
              }`}
            >
              <h3 className="mb-2 flex justify-between px-1 text-sm font-semibold text-slate-700">
                {STATUS_LABEL[status]}
                <span className="font-normal text-slate-500">{cards.length}</span>
              </h3>
              <div className="space-y-2">
                {cards.map((job) => (
                  <Card key={job.id} job={job} onOpen={onOpen} />
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Card({ job, onOpen }: { job: Job; onOpen: (id: number) => void }) {
  return (
    <button
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", String(job.id));
        e.dataTransfer.effectAllowed = "move";
      }}
      onClick={() => onOpen(job.id)}
      className="block w-full cursor-grab rounded-md border border-slate-200 bg-white p-2.5 text-left shadow-sm hover:border-slate-400 active:cursor-grabbing"
    >
      <p className="line-clamp-2 text-sm font-medium text-slate-900">{job.title}</p>
      <p className="mt-0.5 truncate text-xs text-slate-600">{job.company}</p>
      <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
        <span>{job.applied_at ? `applied ${ago(job.applied_at)}` : "not applied"}</span>
        {job.score !== null && (
          <span className="scale-90">
            <ScoreBadge score={job.score} eligible={job.eligible} />
          </span>
        )}
      </div>
    </button>
  );
}
