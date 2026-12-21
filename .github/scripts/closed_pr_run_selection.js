"use strict";

const ACTIVE_RUN_STATUSES = new Set(["queued", "pending", "in_progress", "waiting", "requested"]);
const RUN_EVENTS = Object.freeze(["pull_request", "pull_request_target"]);

function shouldCancelRun(run, target) {
  if (Number(run.id) === target.currentRunId || !ACTIVE_RUN_STATUSES.has(run.status)) {
    return false;
  }

  const pullRequests = Array.isArray(run.pull_requests) ? run.pull_requests : [];
  if (pullRequests.some((item) => target.openHeadPRNumbers.has(item.number))) {
    return false;
  }

  const exactHeadMatch =
    Boolean(target.head.repository) &&
    run.head_repository?.full_name === target.head.repository &&
    run.head_branch === target.head.ref &&
    run.head_sha === target.head.sha;

  if (exactHeadMatch && target.hasOpenHeadCollision) {
    return false;
  }

  const closedPRMatch = pullRequests.some((item) => item.number === target.pullNumber);
  return closedPRMatch || (exactHeadMatch && !target.hasOpenHeadCollision);
}

module.exports = {
  ACTIVE_RUN_STATUSES,
  RUN_EVENTS,
  shouldCancelRun,
};
