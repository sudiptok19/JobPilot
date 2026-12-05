import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { JobStatus } from "./api";

export const STATUS_LABEL: Record<JobStatus, string> = {
  new: "New",
  shortlisted: "Shortlisted",
  applied: "Applied",
  oa: "OA",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  skipped: "Skipped",
};

export const ALL_STATUSES = Object.keys(STATUS_LABEL) as JobStatus[];

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-slate-900 text-white hover:bg-slate-700 disabled:bg-slate-400",
  secondary:
    "bg-white text-slate-800 ring-1 ring-slate-300 hover:bg-slate-100 disabled:text-slate-400",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
  danger: "text-red-700 hover:bg-red-50",
};

export function Button({
  variant = "secondary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
      {...props}
    />
  );
}

/** A link styled as a button. Job pages open in a new tab; we never fill or submit them. */
export function LinkButton({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1.5 rounded-md bg-white px-3 py-1.5 text-sm font-medium text-slate-800 ring-1 ring-slate-300 hover:bg-slate-100"
    >
      {children}
    </a>
  );
}

export function ScoreBadge({ score, eligible }: { score: number | null; eligible: boolean | null }) {
  if (score === null) {
    return (
      <span className="inline-block w-12 rounded-md bg-slate-100 py-1 text-center text-sm text-slate-500">
        –
      </span>
    );
  }
  const tone =
    eligible === false
      ? "bg-slate-100 text-slate-500 line-through"
      : score >= 70
        ? "bg-emerald-100 text-emerald-900"
        : score >= 50
          ? "bg-amber-100 text-amber-900"
          : "bg-slate-100 text-slate-700";
  return (
    <span
      className={`inline-block w-12 rounded-md py-1 text-center text-sm font-semibold tabular-nums ${tone}`}
      title={eligible === false ? "Not eligible" : "Fit score out of 100"}
    >
      {Math.round(score)}
    </span>
  );
}

export function StatusPill({ status }: { status: JobStatus }) {
  return (
    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Chips({ items, tone = "slate" }: { items: string[]; tone?: "slate" | "blue" }) {
  if (items.length === 0) return <span className="text-sm text-slate-400">none listed</span>;
  const color = tone === "blue" ? "bg-blue-50 text-blue-900" : "bg-slate-100 text-slate-700";
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <span key={item} className={`rounded px-2 py-0.5 text-xs ${color}`}>
          {item}
        </span>
      ))}
    </div>
  );
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">
      {error}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-10 text-center text-sm text-slate-500">
      {children}
    </div>
  );
}

export function daysAgo(iso: string | null): number | null {
  if (!iso) return null;
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

export function ago(iso: string | null): string {
  const days = daysAgo(iso);
  if (days === null) return "date unknown";
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  return `${days}d ago`;
}

export const errorText = (error: unknown) =>
  error instanceof Error ? error.message : String(error);
