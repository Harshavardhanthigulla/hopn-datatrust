import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { errorMessage } from "../lib/errors.ts";
import { buildCheck, describeCheck, draftFrom, emptyDraft, listOf, makeId, PATTERN_PRESETS } from "../lib/rules.ts";

const packs = ["supplier", "patient", "finance", "product"].map(name =>
  JSON.parse(readFileSync(new URL(`../../backend/app/packs/${name}.json`, import.meta.url), "utf8")));
const draft = fields => ({ ...emptyDraft, column: "amount", ...fields });
/** Stored checks may spell out or leave out defaults; compare them without. */
const plain = check => JSON.parse(JSON.stringify(check, (key, value) =>
  value === null || (key === "case_sensitive" && value === false) || (key === "value_type" && value === "date") ? undefined : value));

test("every rule of every domain pack survives opening and saving in the builder", () => {
  for (const pack of packs) for (const rule of pack.rules) {
    const { check, errors } = buildCheck(draftFrom({ description: "", on_critical: "Quarantine", focus: "General", ...rule }));
    assert.deepEqual(errors, {}, `${pack.id}:${rule.id}`);
    assert.deepEqual(plain(check), plain(rule.check), `${pack.id}:${rule.id}`);
    assert.ok(describeCheck(check).endsWith("."));
  }
});

test("each rule type is built from its own fields", () => {
  assert.deepEqual(buildCheck(draft({ type: "number_range", min: "0", max: "" })).check, { type: "number_range", column: "amount", min: 0, max: null });
  assert.deepEqual(buildCheck(draft({ type: "max_age_days", days: "365" })).check, { type: "max_age_days", column: "amount", days: 365 });
  assert.deepEqual(buildCheck(draft({ type: "allowed_values", values: "EUR\n\n USD \nEUR" })).check.values, ["EUR", "USD"]);
  const conditional = buildCheck(draft({ type: "pattern", column: "postcode", conditional: true, ifColumn: "country", ifValues: "DE" })).check;
  assert.equal(describeCheck(conditional), "If country is DE: postcode must have this format: 5 digits (German postcode).");
});

test("incomplete rules name the field to fix", () => {
  const fields = d => Object.keys(buildCheck(d).errors);
  assert.deepEqual(fields(draft({ column: " " })), ["column"]);
  assert.deepEqual(fields(draft({ type: "number_range" })), ["min"]);
  assert.deepEqual(fields(draft({ type: "number_range", min: "5", max: "1" })), ["max"]);
  assert.deepEqual(fields(draft({ type: "number_range", min: "1,5" })), ["min"]);
  assert.deepEqual(fields(draft({ type: "max_age_days", days: "1.5" })), ["days"]);
  assert.deepEqual(fields(draft({ type: "allowed_values", values: "\n " })), ["values"]);
  assert.deepEqual(fields(draft({ type: "compare" })), ["otherColumn"]);
  assert.deepEqual(fields(draft({ conditional: true })), ["ifColumn", "ifValues"]);
  assert.equal(buildCheck(draft({ type: "compare" })).check, null);
});

test("ids are valid for the API, unique and never empty", () => {
  assert.equal(makeId("Lieferant: Prüfung & Größe", []), "lieferant-pruefung-groesse");
  assert.equal(makeId("Cost centre", ["cost-centre", "cost-centre-2"]), "cost-centre-3");
  assert.equal(makeId("供应商", []), "rule");
  assert.match(makeId("x".repeat(200), []), /^[a-z0-9][a-z0-9_-]{0,49}$/);
});

test("presets compile and match what their label says", () => {
  const matches = (index, value) => new RegExp(`^(?:${PATTERN_PRESETS[index].pattern})$`).test(value);
  assert.ok(matches(0, "10115") && !matches(0, "1011"));
  assert.ok(matches(1, "a@example.com") && !matches(1, "a@example"));
  assert.ok(matches(2, "DE89370400440532013000") && matches(3, "42") && matches(4, "AB-1234"));
  assert.deepEqual(listOf("a, b\nc"), ["a, b", "c"]);
});

test("validation errors from the API become one readable line", () => {
  assert.equal(errorMessage("Busy.", "x"), "Busy.");
  assert.equal(errorMessage([{ loc: ["body", "rules", 0, "check"], msg: "Value error, too slow" }], "x"), "rules › 0 › check: too slow");
  assert.equal(errorMessage(undefined, "fallback"), "fallback");
});
