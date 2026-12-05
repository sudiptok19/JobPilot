import { useEffect, useState, type ReactNode } from "react";
import { api, fileUrl, type JobDetail, type JobStatus } from "../api";
import { useTailor } from "../tailoring";
import {
  ALL_STATUSES,
  Button,
  Chips,
  ErrorNote,
  LinkButton,
  STATUS_LABEL,
  ScoreBadge,
  ago,
  errorText,
} from "../ui";

interface Props {
  jobId: number;
  refreshKey: number;
  onClose: () => void;
  onChanged: () => void;
}

/** Everything about one job: requirements, score, tailored PDF, notes, the JD itself. */
export default function JobDrawer({ jobId, refreshKey, onClose, onChanged }: Props) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .job(jobId)
      .then(setJob)
      .catch((e) => setError(errorText(e)));
  }, [jobId, refreshKey]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const save = async (patch: { status?: JobStatus; notes?: string | null }) => {
    try {
      await api.update(jobId, patch);
      onChanged();
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <div className="fixed inset-0 z-20 flex justify-end" role="dialog" aria-modal="true">
      <button className="flex-1 bg-slate-900/30" aria-label="Close" onClick={onClose} />
      <aside className="flex h-full w-full max-w-3xl flex-col overflow-y-auto bg-white shadow-xl">
        <div className="sticky top-0 flex items-start justify-between gap-4 border-b border-slate-200 bg-white px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold">{job?.title ?? "Loading…"}</h2>
            {job && (
              <p className="text-sm text-slate-600">
                {job.company} · {job.location ?? "location not given"} · posted{" "}
                {ago(job.posted_at)} · from {job.source}
              </p>
            )}
          </div>
          <Button variant="ghost" onClick={onClose} aria-label="Close">
            ✕
          </Button>
        </div>
        <div className="space-y-6 px-6 py-5">
          <ErrorNote error={error} />
          {job && <Body job={job} onSave={save} />}
        </div>
      </aside>
    </div>
  );
}

function Body({
  job,
  onSave,
}: {
  job: JobDetail;
  onSave: (patch: { status?: JobStatus; notes?: string | null }) => void;
}) {
  const [notes, setNotes] = useState(job.notes ?? "");
  useEffect(() => setNotes(job.notes ?? ""), [job.notes]);
  const p = job.parsed;

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          Status
          <select
            value={job.status}
            onChange={(e) => onSave({ status: e.target.value as JobStatus })}
            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
          >
            {ALL_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s]}
              </option>
            ))}
          </select>
        </label>
        {job.applied_at && (
          <span className="text-sm text-slate-500">
            Applied {new Date(job.applied_at).toLocaleDateString()}
          </span>
        )}
        {!job.url.startsWith("manual:") && <LinkButton href={job.url}>Open job page ↗</LinkButton>}
      </div>

      <section className="flex gap-4 rounded-lg bg-slate-50 p-4">
        <ScoreBadge score={job.score} eligible={job.eligible} />
        <div className="text-sm">
          <p className="font-medium">
            {job.score === null
              ? "Not scored yet"
              : job.eligible === false
                ? "You're not eligible"
                : "Fit score"}
          </p>
          <p className="text-slate-600">{job.score_why ?? "Run `jobpilot score` to score it."}</p>
        </div>
      </section>

      {p && (
        <section className="grid gap-4 sm:grid-cols-2">
          <Field label="Must have">
            <Chips items={p.must_have} tone="blue" />
          </Field>
          <Field label="Nice to have">
            <Chips items={p.nice_to_have} />
          </Field>
          <Field label="Eligibility">
            <ul className="space-y-0.5 text-sm text-slate-700">
              <li>Graduation: {p.grad_years_allowed.join(", ") || "not stated"}</li>
              <li>Degree: {p.degree_required ?? "not stated"}</li>
              <li>Work: {p.location_type}</li>
              {p.stipend && <li>Stipend: {p.stipend}</li>}
              {p.eligibility_notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </Field>
          <Field label="Keywords">
            <Chips items={p.keywords} />
          </Field>
        </section>
      )}

      <TailorSection job={job} />

      <Field label="Notes">
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          rows={3}
          placeholder="Referral from…, recruiter's name, OA date…"
          className="w-full rounded-md border border-slate-300 p-2 text-sm"
        />
        <Button
          className="mt-2"
          disabled={notes === (job.notes ?? "")}
          onClick={() => onSave({ notes: notes || null })}
        >
          Save notes
        </Button>
      </Field>

      <details className="rounded-lg border border-slate-200">
        <summary className="cursor-pointer px-4 py-2 text-sm font-medium">Job description</summary>
        <pre className="whitespace-pre-wrap px-4 pb-4 font-sans text-sm text-slate-700">
          {job.jd_text}
        </pre>
      </details>
    </>
  );
}

function TailorSection({ job }: { job: JobDetail }) {
  const tailor = useTailor();
  const running = tailor.running.has(job.id);
  const result = tailor.results[job.id];
  const pdf = result?.pdf_url ?? job.resume_url;
  const failed = tailor.errors[job.id];

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-sm font-semibold uppercase tracking-wide text-slate-500">
          Tailored resume
        </h3>
        {pdf && <LinkButton href={fileUrl(pdf)}>Download PDF</LinkButton>}
        <Button variant="primary" disabled={running} onClick={() => tailor.start(job.id)}>
          {running ? "Tailoring… (about a minute)" : pdf ? "Tailor again" : "Tailor resume"}
        </Button>
      </div>
      {failed && <ErrorNote error={`Tailoring failed: ${failed}`} />}
      {result && (
        <div className="space-y-1 text-sm">
          <p className={result.one_page ? "text-emerald-800" : "text-red-700"}>
            {result.one_page
              ? "One page."
              : `${result.pages} pages: trim it with jobpilot render after editing tailored.json.`}{" "}
            Must-haves you have that are on the page: {result.coverage.matched.length}/
            {result.coverage.matched.length + result.coverage.missing.length}
            {result.coverage.missing.length > 0 && ` (missing ${result.coverage.missing.join(", ")})`}
          </p>
          {result.coverage.not_in_master.length > 0 && (
            <p className="text-slate-500">
              Not in your master resume (a learning to-do, not something to add):{" "}
              {result.coverage.not_in_master.join(", ")}
            </p>
          )}
          {result.warnings.map((w) => (
            <p key={w} className="text-amber-800">
              ⚠ {w}
            </p>
          ))}
        </div>
      )}
      {pdf ? (
        <iframe
          src={fileUrl(pdf) + (result ? `?v=${result.at}` : "")}
          title="Tailored resume preview"
          className="h-[36rem] w-full rounded-lg border border-slate-200"
        />
      ) : (
        !running && (
          <p className="text-sm text-slate-500">
            No tailored resume yet. Tailoring only picks and rewords bullets from your master
            resume; it never adds skills you don't have.
          </p>
        )
      )}
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1.5 text-sm font-semibold uppercase tracking-wide text-slate-500">
        {label}
      </h3>
      {children}
    </div>
  );
}
