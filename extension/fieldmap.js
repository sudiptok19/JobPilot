// Decide which profile value a form field wants, from its label/name/autocomplete.
// Pure functions, no DOM: content.js uses them in the page, tests run them in Node.

(function (root) {
  "use strict";

  // Labels longer than this are questions ("Why do you want to work here?"), not
  // contact fields. They're left for you to answer.
  const MAX_LABEL_LENGTH = 60;

  const AUTOCOMPLETE = {
    "given-name": "first_name",
    "family-name": "last_name",
    name: "full_name",
    email: "email",
    tel: "phone",
    "tel-national": "phone",
  };

  // Checked in order: the first match wins, so specific rules come before broad ones.
  const RULES = [
    [null, /\b(preferred|nick) ?(first )?name\b/], // not necessarily your legal name
    ["first_name", /\b(first ?name|given ?name|fname|forename)\b/],
    ["last_name", /\b(last ?name|surname|family ?name|lname)\b/],
    ["linkedin", /\blinked ?in\b/],
    ["github", /\bgit ?hub\b/],
    ["email", /\be ?mail\b/],
    ["phone", /\b(phone|mobile|telephone|tel)\b/],
    ["website", /\b(website|portfolio|personal site|blog)\b/],
    [
      "graduation_year",
      /\b(grad(uation)? (year|date)|year of graduation|class of|expected graduation|expect(ed)? to (graduate|complete)|complete your degree|end date year)\b/,
    ],
    ["school", /\b(school|university|college|institution)\b/],
    ["degree", /^(highest |current )?degree( type| level)?$/],
    ["full_name", /^(full |legal |your )?name$/],
    ["location", /^(current )?(location|city)( city)?$/],
  ];

  function normalize(text) {
    return String(text || "")
      .replace(/([a-z])([A-Z])/g, "$1 $2")
      .toLowerCase()
      .replace(/[_\-[\]().:*?]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  /**
   * field: {label, name, id, autocomplete, type, placeholder}
   * Returns a profile key ("email", "resume", ...) or null to leave the field alone.
   */
  function classifyField(field) {
    const type = String(field.type || "").toLowerCase();
    const label = normalize(field.label);
    const hints = normalize([field.name, field.id, field.placeholder].join(" "));
    if (type === "file") {
      return /\b(resume|cv)\b/.test(`${label} ${hints}`) ? "resume" : null;
    }
    if (["hidden", "submit", "button", "checkbox", "radio", "password"].includes(type)) {
      return null;
    }
    const auto = AUTOCOMPLETE[String(field.autocomplete || "").toLowerCase().trim()];
    if (auto) return auto;
    if (label.length > MAX_LABEL_LENGTH) return null;
    for (const text of [label, hints]) {
      if (!text) continue;
      for (const [key, pattern] of RULES) {
        if (pattern.test(text)) return key;
      }
    }
    return null;
  }

  /** Index of the <option> that best matches the wanted value, or -1. */
  function pickOption(options, wanted) {
    const target = normalize(wanted);
    if (!target) return -1;
    const texts = options.map((o) => normalize(o.text || o.value));
    let index = texts.findIndex((t) => t === target);
    if (index === -1) index = texts.findIndex(
        (t) => t.length > 1 && (t.includes(target) || target.includes(t)),
      );
    return index;
  }

  const api = { classifyField, pickOption, normalize, MAX_LABEL_LENGTH };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JobPilotFields = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
