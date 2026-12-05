// JobPilot content script: fills an application form with your profile and resume.
//
// SAFETY RULE: this script NEVER submits. It does not press buttons, submit forms, or
// send key presses. It only sets field values, highlights them in yellow, and reports
// what it couldn't fill. You review everything and press Submit yourself.
// tests/test_extension.py fails if a click or submit call ever appears in this file.

(function () {
  "use strict";

  const { classifyField, pickOption } = globalThis.JobPilotFields;
  const HIGHLIGHT = "#fff59d";
  const TEXT_TYPES = ["", "text", "email", "tel", "url", "number", "search"];

  function labelOf(el) {
    const parts = [];
    for (const label of el.labels || []) parts.push(label.innerText);
    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy) {
      for (const id of labelledBy.split(/\s+/)) {
        const node = document.getElementById(id);
        if (node) parts.push(node.innerText);
      }
    }
    if (el.getAttribute("aria-label")) parts.push(el.getAttribute("aria-label"));
    if (!parts.length) {
      const wrapper = el.closest("label, .field, .application-question, fieldset");
      const heading = wrapper && wrapper.querySelector("label, legend, .application-label");
      if (heading) parts.push(heading.innerText);
    }
    // The same label is often attached twice (for= and aria-labelledby): keep it once.
    const unique = [...new Set(parts.map((p) => p.replace(/\s+/g, " ").replace(/\*/g, "").trim()))];
    return unique.filter(Boolean).join(" ");
  }

  function describe(el) {
    return {
      label: labelOf(el),
      name: el.name,
      id: el.id,
      autocomplete: el.getAttribute("autocomplete"),
      type: el.tagName === "SELECT" ? "select" : el.tagName === "TEXTAREA" ? "textarea" : el.type,
      placeholder: el.getAttribute("placeholder"),
    };
  }

  function isVisible(el) {
    if (el.type === "file") return true; // file inputs are often hidden behind a styled button
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0 && getComputedStyle(el).visibility !== "hidden";
  }

  function fields() {
    return [...document.querySelectorAll("input, textarea, select")].filter(
      (el) => !el.disabled && !el.readOnly && el.type !== "hidden" && isVisible(el),
    );
  }

  // React-controlled inputs ignore a plain `el.value = x`: use the native setter, then
  // fire input/change so the page's own code sees the new value.
  function setValue(el, value) {
    const proto = Object.getPrototypeOf(el);
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function highlight(el) {
    el.style.backgroundColor = HIGHLIGHT;
    el.style.outline = "2px solid #f5c400";
    el.dataset.jobpilotFilled = "true";
  }

  function fillText(el, value) {
    if (el.value && el.value.trim()) return false; // never overwrite what you typed
    setValue(el, String(value));
    return el.value === String(value); // some widgets reset it: then it isn't filled
  }

  function fillSelect(el, value) {
    if (el.selectedIndex > 0) return false;
    const index = pickOption([...el.options], String(value));
    if (index < 0) return false;
    el.selectedIndex = index;
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

  function attachResume(el, resume) {
    const bytes = Uint8Array.from(atob(resume.base64), (c) => c.charCodeAt(0));
    const file = new File([bytes], resume.name, { type: "application/pdf" });
    const transfer = new DataTransfer();
    transfer.items.add(file);
    el.files = transfer.files;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

  // Autocomplete dropdowns (Greenhouse's Country, Location) need a suggestion picked from
  // their list; typed text alone isn't saved. Leave those for you.
  function isAutocompleteWidget(el) {
    return el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list";
  }

  function fillOne(el, key, profile, resume) {
    if (key === "resume") return resume ? attachResume(el, resume) : false;
    if (isAutocompleteWidget(el)) return false;
    const value = profile[key];
    if (value === null || value === undefined || value === "") return false;
    if (el.tagName === "SELECT") return fillSelect(el, value);
    if (el.tagName === "TEXTAREA" || TEXT_TYPES.includes(el.type)) return fillText(el, value);
    return false;
  }

  function isEmpty(el) {
    if (el.type === "file") return !el.files || el.files.length === 0;
    if (el.type === "checkbox" || el.type === "radio") {
      return !document.querySelector(`input[name="${CSS.escape(el.name)}"]:checked`);
    }
    if (el.tagName === "SELECT") return el.selectedIndex <= 0;
    return !el.value || !el.value.trim();
  }

  function fill(profile, resume) {
    const filled = [];
    const leftForYou = new Set();
    let resumeAttached = false;
    for (const el of fields()) {
      const info = describe(el);
      const key = classifyField(info);
      if (key && fillOne(el, key, profile, resume)) {
        highlight(el);
        filled.push(info.label || key);
        if (key === "resume") resumeAttached = true;
      } else if (info.label && isEmpty(el) && el.dataset.jobpilotFilled !== "true") {
        // Unlabelled inputs are the insides of dropdown widgets, not questions.
        leftForYou.add(info.label);
      }
    }
    return { filled, unfilled: [...leftForYou], resumeAttached };
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    // Only frames that actually contain a form answer (the form may be in an iframe).
    if (fields().length === 0) return false;
    if (message.type === "jobpilot-ping") {
      sendResponse({ url: location.href, fieldCount: fields().length });
    } else if (message.type === "jobpilot-fill") {
      sendResponse(fill(message.profile, message.resume));
    }
    return false;
  });
})();
