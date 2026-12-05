// Run with: node --test extension/tests/*.test.js   (also run by `uv run pytest`)
const test = require("node:test");
const assert = require("node:assert/strict");
const { classifyField, pickOption } = require("../fieldmap.js");

const field = (props) => ({ type: "text", ...props });

test("contact fields by label (Greenhouse style)", () => {
  assert.equal(classifyField(field({ label: "First Name *" })), "first_name");
  assert.equal(classifyField(field({ label: "Last Name" })), "last_name");
  assert.equal(classifyField(field({ label: "Email", type: "email" })), "email");
  assert.equal(classifyField(field({ label: "Phone", type: "tel" })), "phone");
  assert.equal(classifyField(field({ label: "LinkedIn Profile" })), "linkedin");
  assert.equal(classifyField(field({ label: "GitHub URL" })), "github");
  assert.equal(classifyField(field({ label: "Website" })), "website");
  assert.equal(classifyField(field({ label: "School" })), "school");
  assert.equal(classifyField(field({ label: "Degree" })), "degree");
  assert.equal(classifyField(field({ label: "Graduation Year" })), "graduation_year");
  assert.equal(classifyField(field({ label: "Expected graduation date" })), "graduation_year");
  assert.equal(classifyField(field({ label: "Location (City)" })), "location");
  assert.equal(
    classifyField(field({ label: "When do you expect to complete your degree?" })),
    "graduation_year",
  );
  assert.equal(classifyField(field({ label: "End date year", type: "number" })), "graduation_year");
  assert.equal(
    classifyField(field({ label: "LinkedIn Profile, Github, Personal Website, or Portfolio" })),
    "linkedin",
  );
});

test("by name/id when there is no label (Lever style)", () => {
  assert.equal(classifyField(field({ name: "name" })), "full_name");
  assert.equal(classifyField(field({ name: "email" })), "email");
  assert.equal(classifyField(field({ name: "urls[LinkedIn]" })), "linkedin");
  assert.equal(classifyField(field({ name: "urls[GitHub]" })), "github");
  assert.equal(classifyField(field({ name: "urls[Portfolio]" })), "website");
  assert.equal(classifyField(field({ id: "firstName" })), "first_name");
  assert.equal(classifyField(field({ id: "last_name" })), "last_name");
});

test("autocomplete wins", () => {
  assert.equal(classifyField(field({ label: "Name", autocomplete: "given-name" })), "first_name");
  assert.equal(classifyField(field({ label: "Contact", autocomplete: "email" })), "email");
});

test("resume upload, but not cover letter", () => {
  assert.equal(classifyField({ type: "file", label: "Resume/CV" }), "resume");
  assert.equal(classifyField({ type: "file", name: "resume" }), "resume");
  assert.equal(classifyField({ type: "file", label: "Cover Letter" }), null);
});

test("custom questions are left for you", () => {
  const long = "Why are you interested in this internship and what would you like to learn?";
  assert.equal(classifyField(field({ label: long, type: "textarea" })), null);
  assert.equal(
    classifyField(field({ label: "Are you legally authorized to work in the country?" })),
    null,
  );
  assert.equal(classifyField(field({ label: "Which location would you prefer to work from?" })), null);
  assert.equal(classifyField(field({ label: "Preferred name" })), null);
  assert.equal(classifyField(field({ label: "Preferred First Name" })), null);
  assert.equal(classifyField(field({ label: "How did you hear about us?" })), null);
  assert.equal(classifyField(field({ label: "Is this degree related to the role?" })), null);
  assert.equal(classifyField(field({ label: "Discipline" })), null);
});

test("never touches buttons, checkboxes, radios or passwords", () => {
  for (const type of ["submit", "button", "checkbox", "radio", "hidden", "password"]) {
    assert.equal(classifyField({ type, label: "Email" }), null, type);
  }
});

test("pickOption: exact, then contains", () => {
  const options = [{ text: "Select..." }, { text: "2027" }, { text: "2028" }, { text: "2029" }];
  assert.equal(pickOption(options, "2028"), 2);
  const degrees = [{ text: "" }, { text: "Bachelor's Degree" }, { text: "Master's Degree" }];
  assert.equal(pickOption(degrees, "Master's Degree"), 2);
  assert.equal(pickOption([{ text: "Yes" }, { text: "No" }], "2028"), -1);
  assert.equal(pickOption(options, ""), -1);
});
