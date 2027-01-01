const assert = require("node:assert/strict");
const test = require("node:test");
const reconcile = require("./issue-labels.cjs");

test("reconciles closed issues and leaves open issues and existing outcomes intact", async () => {
  const issues = new Map([
    [1, { state: "closed", state_reason: "completed", labels: ["ready-for-agent", "bug"] }],
    [2, { state: "closed", state_reason: "completed", labels: ["ready-for-human", "needs-Omar"] }],
    [3, { state: "closed", state_reason: "duplicate", labels: ["merged", "needs-triage"] }],
    [4, { state: "open", labels: ["ready-for-agent"] }],
    [5, { state: "closed", labels: ["ready-for-agent"], pull_request: {} }],
  ]);
  const warnings = [];
  const closuresChecked = [];
  const github = {
    paginate: async () => Array.from(issues, ([number, issue]) => ({ number, ...issue })),
    rest: {
      issues: {
        get: async ({ issue_number }) => {
          const issue = issues.get(issue_number);
          return { data: { ...issue, labels: issue.labels.map((name) => ({ name })) } };
        },
        removeLabel: async ({ issue_number, name }) => {
          const issue = issues.get(issue_number);
          issue.labels = issue.labels.filter((label) => label !== name);
        },
        addLabels: async ({ issue_number, labels }) => {
          issues.get(issue_number).labels.push(...labels);
        },
      },
    },
    graphql: async (_query, { number }) => {
      closuresChecked.push(number);
      const closer = number === 1 ? { merged: true } : null;
      return { repository: { issue: { timelineItems: { nodes: [{ closer }] } } } };
    },
  };
  const context = { repo: { owner: "7kim", repo: "finjan" }, payload: {} };
  const core = { warning: (message) => warnings.push(message) };

  await reconcile(github, context, core);
  await reconcile(github, { ...context, payload: { issue: { number: 1 } } }, core);

  assert.deepEqual(Array.from(issues.values(), ({ labels }) => labels), [
    ["bug", "resolved"], [], ["merged"], ["ready-for-agent"], ["ready-for-agent"],
  ]);
  assert.deepEqual(closuresChecked, [1, 2]);
  assert.deepEqual(warnings, ["Issue #2 needs an outcome label confirmed by triage."]);
});
