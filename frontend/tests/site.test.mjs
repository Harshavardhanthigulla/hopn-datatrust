import assert from "node:assert/strict";
import { test } from "node:test";
import { agentPackages, packages } from "../lib/site.ts";

test("the three agent packages, with no prices", () => {
  assert.deepEqual(agentPackages.map(p => p.name), ["Agent Data Readiness Check", "Fix and Guardrails", "Agent Data Monitoring"]);
  assert.doesNotMatch(JSON.stringify(agentPackages), /[€$£]|\bEUR\b|\bUSD\b|price/i);
});

test("every package has its own id, so a quote request preselects the right one", () => {
  const ids = [...packages, ...agentPackages].map(p => p.id);
  assert.equal(new Set(ids).size, ids.length);
});
