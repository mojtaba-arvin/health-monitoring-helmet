import http from "k6/http";
import { check, sleep } from "k6";
import { Trend } from "k6/metrics";

const seed = Number(__ENV.SEED || "955");
const runId = __ENV.RUN_ID;
if (!/^[0-9a-f]{32}$/.test(runId || "")) {
  throw new Error("RUN_ID must be a 32-character hexadecimal UUID");
}
const profile = __ENV.PROFILE || "load";
const deviceCount = Number(__ENV.DEVICE_COUNT || "1000");
const vus = Number(__ENV.VUS || String(deviceCount));
const duration = __ENV.DURATION || (profile === "soak" ? "10m" : "60s");
const thinkTimeSeconds = Number(__ENV.THINK_TIME_SECONDS || "5");
const baseUrl = __ENV.BASE_URL;
const deviceToken = __ENV.DEVICE_TOKEN;
const queueDepth = new Trend("queue_depth");
const queueWait = new Trend("queue_wait_ms");

if (!baseUrl || !deviceToken) {
  throw new Error("BASE_URL and DEVICE_TOKEN are required; use the local benchmark runner.");
}
if (!Number.isInteger(vus) || vus < 1 || vus > deviceCount) {
  throw new Error("VUS must be an integer between 1 and DEVICE_COUNT.");
}
if (!Number.isFinite(thinkTimeSeconds) || thinkTimeSeconds < 0) {
  throw new Error("THINK_TIME_SECONDS must be a non-negative number.");
}

export const options = {
  scenarios: {
    synthetic_devices: {
      executor: "constant-vus",
      vus,
      duration,
      gracefulStop: "10s"
    }
  },
  summaryTrendStats: ["avg", "min", "med", "max", "p(50)", "p(95)", "p(99)"]
};

export default function () {
  const deviceNumber = ((__VU - 1) % deviceCount) + 1;
  const deviceId = "bench-device-" + String(deviceNumber).padStart(4, "0");
  const sequence = __ITER + 1;
  const eventId = "bench-955-" + seed + "-" + runId + "-"
    + deviceNumber + "-" + sequence;
  const traceId = runId.slice(0, 16)
    + Number(__VU).toString(16).padStart(8, "0")
    + Number(sequence).toString(16).padStart(8, "0");
  const spanId = Number(__VU).toString(16).padStart(8, "0")
    + Number(sequence).toString(16).padStart(8, "0");

  const payload = {
    event_id: eventId,
    device_id: deviceId,
    sequence,
    device_timestamp_ms: sequence * 1000,
    state: "current",
    fault_code: null,
    source_class: "synthetic",
    human_data: false
  };

  const response = http.post(
    baseUrl + "/v1/events",
    JSON.stringify(payload),
    {
      headers: {
        Authorization: "Bearer " + deviceToken,
        "Content-Type": "application/json",
        traceparent: "00-" + traceId + "-" + spanId + "-01"
      }
    }
  );

  const depthHeader = response.headers["X-Queue-Depth"];
  const waitHeader = response.headers["X-Queue-Wait-Ms"];
  const depth = Number(depthHeader);
  const waitMs = Number(waitHeader);
  if (depthHeader !== undefined && Number.isFinite(depth) && depth >= 0) queueDepth.add(depth);
  if (waitHeader !== undefined && Number.isFinite(waitMs) && waitMs >= 0) queueWait.add(waitMs);

  check(response, {
    "event receives durable acknowledgement": (r) => {
      if (r.status !== 200 && r.status !== 201) return false;
      try {
        return JSON.parse(r.body).ack === "durable-commit";
      } catch (_error) {
        return false;
      }
    }
  });

  if (thinkTimeSeconds > 0) sleep(thinkTimeSeconds);
}

export function handleSummary(data) {
  const summaryPath = __ENV.SUMMARY_PATH;
  const serialized = JSON.stringify(data);
  const output = { stdout: serialized };
  if (summaryPath) output[summaryPath] = serialized;
  return output;
}
