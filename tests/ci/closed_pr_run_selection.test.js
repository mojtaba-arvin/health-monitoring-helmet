"use strict";

const assert = require("node:assert/strict");
const {
  ACTIVE_RUN_STATUSES,
  RUN_EVENTS,
  shouldCancelRun,
  waitForCancellationSettlement,
} = require("../../.github/scripts/closed_pr_run_selection.js");

const target = {
  pullNumber: 1099,
  head: {
    repository: "mojtaba-arvin/health-monitoring-helmet",
    ref: "test/closed-pr-fixture",
    sha: "a".repeat(40),
  },
  currentRunId: 999,
  openPRNumbers: new Set(),
  hasOpenHeadCollision: false,
};

const fixtureRun = (id, status, overrides = {}) => ({
  id,
  status,
  event: "pull_request",
  head_repository: { full_name: target.head.repository },
  head_branch: target.head.ref,
  head_sha: target.head.sha,
  pull_requests: [],
  ...overrides,
});

assert.deepEqual(RUN_EVENTS, ["pull_request", "pull_request_target"]);
assert.deepEqual(
  Array.from(ACTIVE_RUN_STATUSES).sort(),
  ["in_progress", "pending", "queued", "requested", "waiting"],
);
assert.equal(shouldCancelRun(fixtureRun(1, "queued"), target), true);
assert.equal(shouldCancelRun(fixtureRun(2, "pending", { event: "pull_request_target" }), target), true);
assert.equal(shouldCancelRun(fixtureRun(3, "waiting"), target), true);
assert.equal(shouldCancelRun(fixtureRun(4, "requested"), target), true);
assert.equal(
  shouldCancelRun(
    fixtureRun(5, "in_progress", {
      pull_requests: [{ number: 1099 }],
      head_sha: "b".repeat(40),
    }),
    target,
  ),
  true,
);
assert.equal(shouldCancelRun(fixtureRun(6, "in_progress", { head_sha: "b".repeat(40) }), target), false);
assert.equal(shouldCancelRun(fixtureRun(7, "in_progress", { head_branch: "another-branch" }), target), false);
assert.equal(
  shouldCancelRun(
    fixtureRun(8, "in_progress", {
      head_repository: { full_name: "fork/health-monitoring-helmet" },
    }),
    target,
  ),
  false,
);
assert.equal(shouldCancelRun(fixtureRun(9, "completed"), target), false);
assert.equal(shouldCancelRun(fixtureRun(999, "queued"), target), false);

const openCollisionTarget = {
  ...target,
  hasOpenHeadCollision: true,
  openPRNumbers: new Set([1100]),
};
assert.equal(shouldCancelRun(fixtureRun(10, "queued"), openCollisionTarget), false);
assert.equal(
  shouldCancelRun(
    fixtureRun(11, "queued", { pull_requests: [{ number: 1100 }] }),
    openCollisionTarget,
  ),
  false,
);
assert.equal(
  shouldCancelRun(
    fixtureRun(12, "queued", { pull_requests: [{ number: 1099 }] }),
    openCollisionTarget,
  ),
  false,
);
assert.equal(
  shouldCancelRun(
    fixtureRun(14, "queued", { pull_requests: [{ number: 1099 }, { number: 1200 }] }),
    { ...target, openPRNumbers: new Set([1200]) },
  ),
  false,
);
const missingMetadata = fixtureRun(13, "pending");
delete missingMetadata.pull_requests;
assert.equal(shouldCancelRun(missingMetadata, target), true);
assert.equal(
  shouldCancelRun(
    fixtureRun(15, "queued", {
      head_repository: null,
      pull_requests: [{ number: 1099 }],
    }),
    target,
  ),
  true,
);
assert.equal(shouldCancelRun(fixtureRun(16, "queued", { head_repository: null }), target), false);


async function testCancellationSettlement() {
  let currentTime = 0;
  let reads = 0;
  const states = ["queued", "in_progress", "completed"];
  const settled = await waitForCancellationSettlement({
    runIds: [42],
    getRun: async (id) => ({
      id,
      status: states[Math.min(reads++, states.length - 1)],
      conclusion: id === 42 ? "cancelled" : null,
    }),
    timeoutMs: 10,
    pollIntervalMs: 5,
    now: () => currentTime,
    sleep: async (ms) => {
      currentTime += ms;
    },
  });
  assert.equal(settled.timedOut, false);
  assert.deepEqual(settled.remaining, []);
  assert.equal(settled.readback[0].status, "completed");
  assert.equal(reads, 3);

  let stuckTime = 0;
  const stuck = await waitForCancellationSettlement({
    runIds: [43],
    getRun: async (id) => ({ id, status: "queued", conclusion: null }),
    timeoutMs: 10,
    pollIntervalMs: 5,
    now: () => stuckTime,
    sleep: async (ms) => {
      stuckTime += ms;
    },
  });
  assert.equal(stuck.timedOut, true);
  assert.deepEqual(stuck.remaining.map((run) => run.id), [43]);
}

testCancellationSettlement()
  .then(() => console.log("closed-PR run selection and cancellation settlement fixtures: PASS"))
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });

