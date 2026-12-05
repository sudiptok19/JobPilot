import { useState, type FormEvent } from "react";
import { api } from "../api";
import { Button, ErrorNote, errorText } from "../ui";

interface Props {
  onAdded: (id: number) => void;
}

/** Add a job found anywhere (LinkedIn, Internshala, a friend's referral) by pasting its JD. */
export default function PasteJd({ onAdded }: Props) {
  const [form, setForm] = useState({ jd_text: "", url: "", company: "", title: "", location: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (key: keyof typeof form) => (value: string) => setForm((f) => ({ ...f, [key]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const optional = Object.fromEntries(
        Object.entries(form).filter(([key, value]) => key !== "jd_text" && value.trim()),
      );
      const job = await api.addManual({ jd_text: form.jd_text, ...optional });
      setForm({ jd_text: "", url: "", company: "", title: "", location: "" });
      onAdded(job.id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="max-w-3xl space-y-4">
      <div>
        <h2 className="text-lg font-semibold">Add a job</h2>
        <p className="text-sm text-slate-500">
          Found a posting somewhere else? Paste its description. JobPilot reads the company,
          title, skills and eligibility from it and scores it. You copy the text yourself; it
          never logs in to or scrapes LinkedIn.
        </p>
      </div>
      <form onSubmit={submit} className="space-y-3">
        <textarea
          required
          minLength={20}
          rows={12}
          value={form.jd_text}
          onChange={(e) => set("jd_text")(e.target.value)}
          placeholder="Paste the full job description here…"
          className="w-full rounded-md border border-slate-300 p-3 text-sm"
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label="Link to the posting" value={form.url} onChange={set("url")} />
          <Input label="Location" value={form.location} onChange={set("location")} />
          <Input label="Company (optional, read from the JD)" value={form.company} onChange={set("company")} />
          <Input label="Title (optional, read from the JD)" value={form.title} onChange={set("title")} />
        </div>
        <ErrorNote error={error} />
        <Button type="submit" variant="primary" disabled={busy || form.jd_text.trim().length < 20}>
          {busy ? "Reading the description…" : "Add and score"}
        </Button>
      </form>
    </section>
  );
}

function Input({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block text-sm text-slate-600">
      {label}
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-sm text-slate-900"
      />
    </label>
  );
}
