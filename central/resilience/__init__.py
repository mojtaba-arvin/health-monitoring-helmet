"""Central service-resilience primitives.

These are explicit-policy building blocks, not production capacity defaults.
The durable outbox remains the source of truth for event identity, persistence,
and recovery (see ADR 0021). The priority queue here is a bounded scheduling
view over durable pending records; callers persist before enqueueing and
acknowledge the durable record only after successful processing.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping


_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class ResilienceError(RuntimeError):
    """Base error for a rejected or unavailable resilience operation."""


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class WorkloadClass(str, Enum):
    CRITICAL = "critical"
    NON_CRITICAL = "non_critical"


class CircuitOpenError(ResilienceError):
    """A downstream circuit is open or its half-open probe is occupied."""

    def __init__(self, retry_after_seconds: float) -> None:
        self.retry_after_seconds = max(0.0, float(retry_after_seconds))
        super().__init__("downstream circuit is open")


class BulkheadFullError(ResilienceError):
    """The selected workload class has exhausted its own concurrency limit."""


class BackpressureError(ResilienceError):
    """A bounded queue cannot safely admit another item."""


class QueueConflictError(ResilienceError):
    """An event identity was reused with different content or state."""


class QueueSequenceError(ResilienceError):
    """A source attempted to enqueue a non-increasing sequence."""


@dataclass(frozen=True)
class CircuitBreakerPolicy:
    failure_threshold: int
    reset_timeout_seconds: float
    half_open_success_threshold: int
    half_open_max_calls: int

    def __post_init__(self) -> None:
        if type(self.failure_threshold) is not int or self.failure_threshold < 1:
            raise ValueError("failure_threshold must be a positive integer")
        if type(self.reset_timeout_seconds) not in (int, float) or not math.isfinite(self.reset_timeout_seconds) or self.reset_timeout_seconds <= 0:
            raise ValueError("reset_timeout_seconds must be finite and positive")
        if type(self.half_open_success_threshold) is not int or self.half_open_success_threshold < 1:
            raise ValueError("half_open_success_threshold must be a positive integer")
        if type(self.half_open_max_calls) is not int or self.half_open_max_calls < 1:
            raise ValueError("half_open_max_calls must be a positive integer")


class CircuitBreaker:
    """Thread-safe CLOSED/OPEN/HALF_OPEN breaker using an injected monotonic clock."""

    def __init__(
        self,
        policy: CircuitBreakerPolicy,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not isinstance(policy, CircuitBreakerPolicy) or not callable(clock):
            raise ValueError("a circuit-breaker policy and monotonic clock are required")
        self.policy = policy
        self._clock = clock
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._half_open_in_flight = 0
        self._half_open_successes = 0

    def _refresh_locked(self, now: float) -> None:
        if self._state is CircuitState.OPEN and self._opened_at is not None:
            elapsed = max(0.0, now - self._opened_at)
            if elapsed >= self.policy.reset_timeout_seconds:
                self._state = CircuitState.HALF_OPEN
                self._half_open_in_flight = 0
                self._half_open_successes = 0

    @property
    def state(self) -> CircuitState:
        with self._lock:
            self._refresh_locked(self._clock())
            return self._state

    @property
    def failure_count(self) -> int:
        with self._lock:
            return self._failure_count

    def _open_locked(self, now: float) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = now
        self._failure_count = self.policy.failure_threshold
        self._half_open_in_flight = 0
        self._half_open_successes = 0

    def _admit(self) -> bool:
        """Return whether this call owns a half-open probe slot."""
        with self._lock:
            now = self._clock()
            self._refresh_locked(now)
            if self._state is CircuitState.OPEN:
                opened_at = self._opened_at if self._opened_at is not None else now
                elapsed = max(0.0, now - opened_at)
                raise CircuitOpenError(self.policy.reset_timeout_seconds - elapsed)
            if self._state is CircuitState.HALF_OPEN:
                if self._half_open_in_flight >= self.policy.half_open_max_calls:
                    raise CircuitOpenError(0.0)
                self._half_open_in_flight += 1
                return True
            return False

    def _record_success(self, half_open_probe: bool) -> None:
        with self._lock:
            if half_open_probe:
                if self._state is not CircuitState.HALF_OPEN:
                    return
                self._half_open_in_flight = max(0, self._half_open_in_flight - 1)
                self._half_open_successes += 1
                if self._half_open_successes >= self.policy.half_open_success_threshold:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._opened_at = None
                    self._half_open_successes = 0
            elif self._state is CircuitState.CLOSED:
                self._failure_count = 0

    def _record_failure(self, half_open_probe: bool) -> None:
        with self._lock:
            now = self._clock()
            if half_open_probe:
                if self._state is CircuitState.HALF_OPEN:
                    self._half_open_in_flight = max(0, self._half_open_in_flight - 1)
                    self._open_locked(now)
                return
            if self._state is CircuitState.CLOSED:
                self._failure_count += 1
                if self._failure_count >= self.policy.failure_threshold:
                    self._open_locked(now)

    def call(self, operation: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        if not callable(operation):
            raise ValueError("operation must be callable")
        half_open_probe = self._admit()
        try:
            result = operation(*args, **kwargs)
        except Exception:
            self._record_failure(half_open_probe)
            raise
        self._record_success(half_open_probe)
        return result


class RetryPolicy:
    """Bounded exponential retry with an injected, testable jitter source."""

    def __init__(
        self,
        *,
        max_attempts: int,
        base_delay_seconds: float,
        max_delay_seconds: float,
        jitter_ratio: float,
        jitter_source: Callable[[], float],
    ) -> None:
        if type(max_attempts) is not int or not 1 <= max_attempts <= 20:
            raise ValueError("max_attempts must be between 1 and 20")
        if type(base_delay_seconds) not in (int, float) or not math.isfinite(base_delay_seconds) or base_delay_seconds <= 0:
            raise ValueError("base_delay_seconds must be finite and positive")
        if type(max_delay_seconds) not in (int, float) or not math.isfinite(max_delay_seconds) or max_delay_seconds < base_delay_seconds:
            raise ValueError("max_delay_seconds must be finite and at least the base delay")
        if type(jitter_ratio) not in (int, float) or not math.isfinite(jitter_ratio) or not 0 <= jitter_ratio < 1:
            raise ValueError("jitter_ratio must be finite and in [0, 1)")
        if not callable(jitter_source):
            raise ValueError("jitter_source must be callable")
        self.max_attempts = max_attempts
        self.base_delay_seconds = float(base_delay_seconds)
        self.max_delay_seconds = float(max_delay_seconds)
        self.jitter_ratio = float(jitter_ratio)
        self.jitter_source = jitter_source

    def delay_for_attempt(self, attempt: int) -> float:
        """Return the delay after a failed 1-based attempt; the final attempt has no delay."""
        if type(attempt) is not int or not 1 <= attempt < self.max_attempts:
            raise ValueError("attempt must identify a retry before the final attempt")
        sample = self.jitter_source()
        if type(sample) not in (int, float) or not math.isfinite(sample) or not 0 <= sample <= 1:
            raise ValueError("jitter_source must return a finite value in [0, 1]")
        exponential = min(self.max_delay_seconds, self.base_delay_seconds * (2 ** (attempt - 1)))
        jittered = exponential * (1 + self.jitter_ratio * (2 * float(sample) - 1))
        return min(self.max_delay_seconds, max(0.0, jittered))

    def run(
        self,
        operation: Callable[[], Any],
        *,
        retryable: Callable[[Exception], bool],
        sleep: Callable[[float], Any],
    ) -> Any:
        """Retry only explicitly classified transient exceptions; sleeping is injected."""
        if not callable(operation) or not callable(retryable) or not callable(sleep):
            raise ValueError("operation, retryable predicate, and sleep function are required")
        for attempt in range(1, self.max_attempts + 1):
            try:
                return operation()
            except Exception as exc:
                if attempt >= self.max_attempts or not retryable(exc):
                    raise
                sleep(self.delay_for_attempt(attempt))
        raise AssertionError("bounded retry loop exhausted without a result or exception")


class _BulkheadPermit:
    def __init__(self, semaphore: threading.BoundedSemaphore) -> None:
        self._semaphore = semaphore
        self._released = False
        self._lock = threading.Lock()

    def release(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
            self._semaphore.release()

    def __enter__(self) -> "_BulkheadPermit":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.release()


class Bulkhead:
    """Independent concurrency pools prevent non-critical work starving critical work."""

    def __init__(self, *, critical_limit: int, non_critical_limit: int) -> None:
        if type(critical_limit) is not int or critical_limit < 1:
            raise ValueError("critical_limit must be a positive integer")
        if type(non_critical_limit) is not int or non_critical_limit < 1:
            raise ValueError("non_critical_limit must be a positive integer")
        self._semaphores = {
            WorkloadClass.CRITICAL: threading.BoundedSemaphore(critical_limit),
            WorkloadClass.NON_CRITICAL: threading.BoundedSemaphore(non_critical_limit),
        }

    def acquire(
        self,
        workload: WorkloadClass | str,
        *,
        timeout: float = 0.0,
    ) -> _BulkheadPermit:
        try:
            workload_class = WorkloadClass(workload)
        except (TypeError, ValueError) as exc:
            raise ValueError("workload must be critical or non_critical") from exc
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout < 0:
            raise ValueError("timeout must be finite and non-negative")
        semaphore = self._semaphores[workload_class]
        acquired = semaphore.acquire(blocking=False) if timeout == 0 else semaphore.acquire(timeout=float(timeout))
        if not acquired:
            raise BulkheadFullError(f"{workload_class.value} bulkhead is full")
        return _BulkheadPermit(semaphore)

    def execute(
        self,
        workload: WorkloadClass | str,
        operation: Callable[..., Any],
        *args: Any,
        timeout: float = 0.0,
        **kwargs: Any,
    ) -> Any:
        if not callable(operation):
            raise ValueError("operation must be callable")
        with self.acquire(workload, timeout=timeout):
            return operation(*args, **kwargs)


@dataclass(frozen=True)
class QueueItem:
    event_id: str
    source_id: str
    sequence: int
    priority: WorkloadClass | str
    payload: Mapping[str, Any]


@dataclass(frozen=True)
class _QueuedItem:
    item: QueueItem
    payload_json: str
    fingerprint: str
    arrival: int

    def public_item(self) -> QueueItem:
        return QueueItem(
            event_id=self.item.event_id,
            source_id=self.item.source_id,
            sequence=self.item.sequence,
            priority=self.item.priority,
            payload=json.loads(self.payload_json),
        )


class BoundedPriorityQueue:
    """Bounded scheduler over durable outbox rows, not a replacement for durable storage.

    Critical work can consume a reserved portion of total capacity. Across
    sources, critical queue heads are selected first; within a source, FIFO
    sequence is never bypassed. The durable outbox must enforce event identity
    and source sequence across process restarts and after this queue's bounded
    recent-completion dedupe window.
    """

    def __init__(self, *, max_items: int, critical_reserve: int) -> None:
        if type(max_items) is not int or max_items < 1:
            raise ValueError("max_items must be a positive integer")
        if type(critical_reserve) is not int or not 0 <= critical_reserve < max_items:
            raise ValueError("critical_reserve must be non-negative and smaller than max_items")
        self.max_items = max_items
        self.critical_reserve = critical_reserve
        self._lock = threading.RLock()
        self._queues: dict[str, deque[_QueuedItem]] = {}
        self._inflight: dict[str, _QueuedItem] = {}
        self._inflight_sources: set[str] = set()
        self._by_id: dict[str, _QueuedItem] = {}
        self._completed: OrderedDict[str, str] = OrderedDict()
        self._last_sequence: dict[str, int] = {}
        self._arrival = 0
        self._critical_count = 0
        self._non_critical_count = 0

    @staticmethod
    def _normalize(item: QueueItem) -> tuple[QueueItem, str, str]:
        if not isinstance(item, QueueItem):
            raise ValueError("queue accepts QueueItem instances only")
        if not isinstance(item.event_id, str) or not _IDENTIFIER.fullmatch(item.event_id):
            raise ValueError("event_id must be a bounded opaque identifier")
        if not isinstance(item.source_id, str) or not _IDENTIFIER.fullmatch(item.source_id):
            raise ValueError("source_id must be a bounded opaque identifier")
        if type(item.sequence) is not int or item.sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        try:
            priority = WorkloadClass(item.priority)
        except (TypeError, ValueError) as exc:
            raise ValueError("priority must be critical or non_critical") from exc
        if not isinstance(item.payload, Mapping):
            raise ValueError("payload must be a JSON object")
        try:
            payload_json = json.dumps(dict(item.payload), sort_keys=True, separators=(",", ":"), allow_nan=False)
            payload_copy = json.loads(payload_json)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain finite JSON-compatible values") from exc
        normalized = QueueItem(item.event_id, item.source_id, item.sequence, priority, payload_copy)
        fingerprint_input = json.dumps(
            {
                "source_id": item.source_id,
                "sequence": item.sequence,
                "priority": priority.value,
                "payload": payload_copy,
            },
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        fingerprint = hashlib.sha256(fingerprint_input.encode("utf-8")).hexdigest()
        return normalized, payload_json, fingerprint

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._by_id)

    @property
    def pending_count(self) -> int:
        with self._lock:
            return sum(len(items) for items in self._queues.values())

    @property
    def inflight_count(self) -> int:
        with self._lock:
            return len(self._inflight)

    def enqueue(self, item: QueueItem) -> bool:
        normalized, payload_json, fingerprint = self._normalize(item)
        with self._lock:
            active = self._by_id.get(normalized.event_id)
            if active is not None:
                if active.fingerprint != fingerprint:
                    raise QueueConflictError("event identity was reused with different content")
                return False
            completed = self._completed.get(normalized.event_id)
            if completed is not None:
                if completed != fingerprint:
                    raise QueueConflictError("completed event identity was reused with different content")
                return False
            last_sequence = self._last_sequence.get(normalized.source_id)
            if last_sequence is not None and normalized.sequence <= last_sequence:
                raise QueueSequenceError("source sequence must increase while work is queued")
            total = self._critical_count + self._non_critical_count
            if total >= self.max_items:
                raise BackpressureError("bounded resilience queue is full")
            if (
                normalized.priority is WorkloadClass.NON_CRITICAL
                and self._non_critical_count >= self.max_items - self.critical_reserve
            ):
                raise BackpressureError("non-critical admission reached the critical reserve boundary")
            self._arrival += 1
            queued = _QueuedItem(normalized, payload_json, fingerprint, self._arrival)
            self._queues.setdefault(normalized.source_id, deque()).append(queued)
            self._by_id[normalized.event_id] = queued
            self._last_sequence[normalized.source_id] = normalized.sequence
            if normalized.priority is WorkloadClass.CRITICAL:
                self._critical_count += 1
            else:
                self._non_critical_count += 1
            return True

    def take(self) -> QueueItem | None:
        """Claim one eligible source head, preferring critical heads across sources."""
        with self._lock:
            candidates = [
                items[0]
                for source_id, items in self._queues.items()
                if items and source_id not in self._inflight_sources
            ]
            if not candidates:
                return None
            selected = min(
                candidates,
                key=lambda queued: (
                    0 if queued.item.priority is WorkloadClass.CRITICAL else 1,
                    queued.arrival,
                ),
            )
            source_id = selected.item.source_id
            queue = self._queues[source_id]
            queue.popleft()
            if not queue:
                del self._queues[source_id]
            self._inflight[selected.item.event_id] = selected
            self._inflight_sources.add(source_id)
            return selected.public_item()

    def ack(self, event_id: str) -> QueueItem:
        with self._lock:
            queued = self._inflight.pop(event_id, None)
            if queued is None:
                raise QueueConflictError("only an in-flight event can be acknowledged")
            source_id = queued.item.source_id
            self._inflight_sources.discard(source_id)
            self._by_id.pop(event_id, None)
            if queued.item.priority is WorkloadClass.CRITICAL:
                self._critical_count -= 1
            else:
                self._non_critical_count -= 1
            self._completed[event_id] = queued.fingerprint
            self._completed.move_to_end(event_id)
            while len(self._completed) > self.max_items:
                self._completed.popitem(last=False)
            if source_id not in self._queues and not any(
                inflight.item.source_id == source_id for inflight in self._inflight.values()
            ):
                self._last_sequence.pop(source_id, None)
            return queued.public_item()

    def retry(self, event_id: str) -> QueueItem:
        with self._lock:
            queued = self._inflight.pop(event_id, None)
            if queued is None:
                raise QueueConflictError("only an in-flight event can be retried")
            source_id = queued.item.source_id
            self._inflight_sources.discard(source_id)
            self._queues.setdefault(source_id, deque()).appendleft(queued)
            return queued.public_item()

    def snapshot(self) -> tuple[QueueItem, ...]:
        """Return active work in original admission order for deterministic recovery tests."""
        with self._lock:
            active = list(self._by_id.values())
            active.sort(key=lambda queued: queued.arrival)
            return tuple(queued.public_item() for queued in active)

    def restore(self, items: list[QueueItem] | tuple[QueueItem, ...]) -> int:
        """Rebuild an empty scheduling view from durable pending/leased outbox rows."""
        with self._lock:
            if self._by_id:
                raise ResilienceError("restore requires an empty queue")
            staged = BoundedPriorityQueue(max_items=self.max_items, critical_reserve=self.critical_reserve)
            restored = 0
            for item in items:
                restored += int(staged.enqueue(item))
            self._queues = staged._queues
            self._inflight = staged._inflight
            self._inflight_sources = staged._inflight_sources
            self._by_id = staged._by_id
            self._completed = staged._completed
            self._last_sequence = staged._last_sequence
            self._arrival = staged._arrival
            self._critical_count = staged._critical_count
            self._non_critical_count = staged._non_critical_count
            return restored


class ResilienceExecutor:
    """Compose explicit retry, circuit-breaker, and workload-isolated bulkhead policies."""

    def __init__(
        self,
        *,
        workload: WorkloadClass | str,
        bulkhead: Bulkhead,
        circuit_breaker: CircuitBreaker,
        retry_policy: RetryPolicy,
    ) -> None:
        try:
            self.workload = WorkloadClass(workload)
        except (TypeError, ValueError) as exc:
            raise ValueError("workload must be critical or non_critical") from exc
        if not isinstance(bulkhead, Bulkhead) or not isinstance(circuit_breaker, CircuitBreaker) or not isinstance(retry_policy, RetryPolicy):
            raise ValueError("bulkhead, circuit breaker, and retry policy are required")
        self.bulkhead = bulkhead
        self.circuit_breaker = circuit_breaker
        self.retry_policy = retry_policy

    def execute(
        self,
        operation: Callable[[], Any],
        *,
        retryable: Callable[[Exception], bool],
        sleep: Callable[[float], Any],
    ) -> Any:
        def attempt() -> Any:
            return self.bulkhead.execute(
                self.workload,
                lambda: self.circuit_breaker.call(operation),
            )
        return self.retry_policy.run(attempt, retryable=retryable, sleep=sleep)


__all__ = [
    "BackpressureError",
    "Bulkhead",
    "BulkheadFullError",
    "BoundedPriorityQueue",
    "CircuitBreaker",
    "CircuitBreakerPolicy",
    "CircuitOpenError",
    "CircuitState",
    "QueueConflictError",
    "QueueItem",
    "QueueSequenceError",
    "ResilienceError",
    "ResilienceExecutor",
    "RetryPolicy",
    "WorkloadClass",
]
