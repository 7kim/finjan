const routingLabels = new Set([
  "needs-triage", "needs-info", "needs-feasibility", "ready-for-agent",
  "ready-for-human", "needs-hakim", "needs-omar", "needs-haddad",
]);
const outcomeLabels = new Set(["resolved", "merged", "duplicate", "wontfix"]);

module.exports = async function reconcile(github, context, core) {
  const repo = context.repo;
  const issues = context.payload.issue
    ? [context.payload.issue]
    : await github.paginate(github.rest.issues.listForRepo, {
        ...repo, state: "closed", per_page: 100,
      });

  for (const item of issues) {
    if (item.pull_request) continue;
    const params = { ...repo, issue_number: item.number };
    const { data: issue } = await github.rest.issues.get(params);
    if (issue.state !== "closed") continue;

    const labels = issue.labels.map(({ name }) => name);
    for (const name of labels.filter((label) => routingLabels.has(label.toLowerCase()))) {
      try {
        await github.rest.issues.removeLabel({ ...params, name });
      } catch (error) {
        if (error.status !== 404) throw error;
      }
    }

    const outcomes = labels.filter((label) => outcomeLabels.has(label.toLowerCase()));
    if (outcomes.length > 1) core.warning(`Issue #${item.number} has multiple outcome labels.`);
    if (outcomes.length > 0) continue;
    if (issue.state_reason === "completed") {
      const { repository } = await github.graphql(
        `query ($owner: String!, $repo: String!, $number: Int!) {
          repository(owner: $owner, name: $repo) {
            issue(number: $number) {
              timelineItems(last: 1, itemTypes: [CLOSED_EVENT]) {
                nodes { ... on ClosedEvent { closer { ... on PullRequest { merged } } } }
              }
            }
          }
        }`,
        { ...repo, number: item.number },
      );
      const [closure] = repository.issue.timelineItems.nodes;
      if (closure?.closer?.merged) {
        await github.rest.issues.addLabels({ ...params, labels: ["resolved"] });
        continue;
      }
    }
    core.warning(`Issue #${item.number} needs an outcome label confirmed by triage.`);
  }
};
