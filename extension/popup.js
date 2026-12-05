// JobPilot popup: find this page's job in your local JobPilot, fill the form, mark applied.
// Talks only to the JobPilot API on localhost. The page itself is only touched by
// content.js, which fills fields and never submits.

const API = "http://localhost:8000";

const $ = (id) => document.getElementById(id);
const state = { tabId: null, pageUrl: null, job: null };

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const child of children) node.append(child);
  return node;
}

async function api(path, init) {
  let response;
  try {
    response = await fetch(API + path, init);
  } catch {
    throw new Error("JobPilot isn't running. Start it with: uv run jobpilot serve");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = new Error(typeof body.detail === "string" ? body.detail : response.statusText);
    error.status = response.status;
    throw error;
  }
  return response;
}

function showError(where, message) {
  where.replaceChildren(el("p", { className: "error", textContent: message }));
}

/** Ask the content script (maybe inside an iframe) for the form's URL. */
async function pingPage() {
  try {
    return await chrome.tabs.sendMessage(state.tabId, { type: "jobpilot-ping" });
  } catch {
    return null; // no content script here: not a Greenhouse/Lever/Ashby form
  }
}

function scoreClass(job) {
  if (job.score === null || job.eligible === false) return "score";
  return job.score >= 70 ? "score good" : job.score >= 50 ? "score ok" : "score";
}

function renderJob(job) {
  const section = $("job");
  if (!job) {
    section.replaceChildren(
      el("p", { className: "muted", textContent: "This job isn't in JobPilot yet." }),
      el("p", {
        className: "muted",
        textContent:
          "You can still fill your details. To attach a tailored resume, add the job in the dashboard (Add a job) first.",
      }),
    );
    return;
  }
  const score = job.score === null ? "–" : String(Math.round(job.score));
  section.replaceChildren(
    el("h2", { textContent: job.title }),
    el("p", { className: "muted", textContent: `${job.company} · ${job.location ?? "location not given"}` }),
    el(
      "p",
      {},
      el("span", { className: scoreClass(job), textContent: score }),
      job.eligible === false ? "Not eligible: " : "",
      job.score_why ?? "not scored yet",
    ),
    el("p", {
      className: job.resume_url ? "ok-text" : "warn-text",
      textContent: job.resume_url
        ? "Tailored resume ready: Fill form attaches it."
        : "No tailored resume yet: tailor one first, or attach yours by hand.",
    }),
  );
  const pill = $("status-pill");
  pill.textContent = job.status;
  pill.hidden = false;
  $("applied").disabled = job.status !== "new" && job.status !== "shortlisted";
  if (!$("applied").disabled) $("applied").textContent = "Mark applied";
  else $("applied").textContent = `Status: ${job.status}`;
  $("tailor").hidden = Boolean(job.resume_url);
}

async function loadJob() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  state.tabId = tab.id;
  const page = await pingPage();
  state.pageUrl = page?.url ?? tab.url ?? null;
  if (!page) {
    $("job").replaceChildren(
      el("p", {
        className: "muted",
        textContent: "Open a Greenhouse, Lever or Ashby application form to use JobPilot here.",
      }),
    );
    return;
  }
  $("fill").disabled = false;
  try {
    const response = await api(`/jobs/match?url=${encodeURIComponent(state.pageUrl)}`);
    state.job = await response.json();
  } catch (error) {
    if (error.status !== 404) return showError($("job"), error.message);
    state.job = null;
  }
  renderJob(state.job);
}

async function resumeForUpload(job) {
  if (!job?.resume_url) return null;
  const response = await api(job.resume_url);
  const bytes = new Uint8Array(await response.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return { name: decodeURIComponent(job.resume_url.split("/").pop()), base64: btoa(binary) };
}

function renderResult(result) {
  const section = $("result");
  section.hidden = false;
  const items = (list) => el("ul", {}, ...list.map((text) => el("li", { textContent: text })));
  section.replaceChildren(
    el("p", {
      className: "ok-text",
      textContent: `Filled ${result.filled.length} field(s), highlighted in yellow.`,
    }),
    result.resumeAttached
      ? el("p", { className: "ok-text", textContent: "Tailored resume attached." })
      : el("p", { className: "warn-text", textContent: "Resume not attached: check the upload field." }),
  );
  if (result.unfilled.length) {
    section.append(
      el("p", { className: "warn-text", textContent: "Fill these yourself:" }),
      items(result.unfilled),
    );
  }
}

async function fillForm() {
  const button = $("fill");
  button.disabled = true;
  button.textContent = "Filling…";
  try {
    const profile = await (await api("/profile")).json();
    const resume = await resumeForUpload(state.job);
    const result = await chrome.tabs.sendMessage(state.tabId, {
      type: "jobpilot-fill",
      profile,
      resume,
    });
    if (!result) throw new Error("Couldn't reach the form on this page. Reload it and try again.");
    renderResult(result);
  } catch (error) {
    $("result").hidden = false;
    showError($("result"), error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Fill form again";
  }
}

async function tailorResume() {
  const button = $("tailor");
  button.disabled = true;
  button.textContent = "Tailoring… keep this open (about a minute)";
  try {
    await api(`/jobs/${state.job.id}/tailor`, { method: "POST" });
    state.job = await (await api(`/jobs/${state.job.id}`)).json();
    renderJob(state.job);
  } catch (error) {
    $("result").hidden = false;
    showError($("result"), `Tailoring failed: ${error.message}`);
  } finally {
    button.disabled = false;
    button.textContent = "Tailor resume";
  }
}

async function markApplied() {
  if (!state.job) return;
  try {
    const response = await api(`/jobs/${state.job.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "applied" }),
    });
    state.job = await response.json();
    renderJob(state.job);
    $("applied").textContent = "Marked applied ✓";
  } catch (error) {
    $("result").hidden = false;
    showError($("result"), error.message);
  }
}

$("fill").addEventListener("click", fillForm);
$("tailor").addEventListener("click", tailorResume);
$("applied").addEventListener("click", markApplied);
loadJob();
