"use strict";

const ACTIVE_RUN_STATUSES = new Set(["queued", "pending", "in_progress", "waiting", "requested"]);
const RUN_EVENTS = Object.freeze(["pull_request", "pull_request_target"]);

function shouldCancelRun(run, target) {
  if (Number(run.id) === target.currentRunId || !ACTIVE_RUN_STATUSES.has(run.status)) {
    return false;
  }

  const pullRequests = Array.isArray(run.pull_requests) ? run.pull_requests : [];
  if (pullRequests.some((item) => target.openPRNumbers.has(item.number))) {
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


async function waitForCancellationSettlement({
  runIds,
  getRun,
  timeoutMs = 60_000,
  pollIntervalMs = 5_000,
  now = () => Date.now(),
  sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
}) {
  const deadline = now() + timeoutMs;
  let readback = [];

  while (true) {
    readback = await Promise.all(runIds.map((runId) => getRun(runId)));
    const remaining = readback.filter((run) => ACTIVE_RUN_STATUSES.has(run.status));
    if (remaining.length === 0) {
      return { readback, remaining, timedOut: false };
    }

    const remainingMs = deadline - now();
    if (remainingMs <= 0) {
      return { readback, remaining, timedOut: true };
    }
    await sleep(Math.min(pollIntervalMs, remainingMs));
  }
}

module.exports = {
  ACTIVE_RUN_STATUSES,
  RUN_EVENTS,
  shouldCancelRun,
  waitForCancellationSettlement,
};
