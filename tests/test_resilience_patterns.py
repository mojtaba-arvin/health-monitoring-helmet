"""Contract tests for the independent Gateway and Central resilience primitives."""
import unittest

from central import resilience as central_resilience
from gateway import resilience as gateway_resilience


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class ResilienceContract:
    module = None

    def item(self, event_id, source_id, sequence, priority, value):
        return self.module.QueueItem(
            event_id=event_id,
            source_id=source_id,
            sequence=sequence,
            priority=priority,
            payload={"value": value},
        )

    def test_circuit_breaker_opens_half_opens_and_closes_deterministically(self):
        clock = FakeClock()
        policy = self.module.CircuitBreakerPolicy(
            failure_threshold=2,
            reset_timeout_seconds=5.0,
            half_open_success_threshold=2,
            half_open_max_calls=1,
        )
        breaker = self.module.CircuitBreaker(policy, clock=clock)

        def fail():
            raise TimeoutError("synthetic downstream outage")

        for _ in range(2):
            with self.assertRaises(TimeoutError):
                breaker.call(fail)
        self.assertEqual(breaker.state, self.module.CircuitState.OPEN)
        with self.assertRaises(self.module.CircuitOpenError) as raised:
            breaker.call(lambda: "must not run")
        self.assertEqual(raised.exception.retry_after_seconds, 5.0)

        clock.advance(5.0)
        self.assertEqual(breaker.state, self.module.CircuitState.HALF_OPEN)
        self.assertEqual(breaker.call(lambda: "probe-1"), "probe-1")
        self.assertEqual(breaker.state, self.module.CircuitState.HALF_OPEN)
        self.assertEqual(breaker.call(lambda: "probe-2"), "probe-2")
        self.assertEqual(breaker.state, self.module.CircuitState.CLOSED)
        self.assertEqual(breaker.failure_count, 0)

    def test_failed_half_open_probe_reopens_the_circuit(self):
        clock = FakeClock()
        breaker = self.module.CircuitBreaker(
            self.module.CircuitBreakerPolicy(
                failure_threshold=1,
                reset_timeout_seconds=2.0,
                half_open_success_threshold=1,
                half_open_max_calls=1,
            ),
            clock=clock,
        )

        def fail():
            raise TimeoutError("still unavailable")

        with self.assertRaises(TimeoutError):
            breaker.call(fail)
        clock.advance(2.0)
        with self.assertRaises(TimeoutError):
            breaker.call(fail)
        self.assertEqual(breaker.state, self.module.CircuitState.OPEN)
        self.assertEqual(breaker.failure_count, 1)

    def test_circuit_breakers_are_isolated_by_workload(self):
        policy = self.module.CircuitBreakerPolicy(
            failure_threshold=1,
            reset_timeout_seconds=1.0,
            half_open_success_threshold=1,
            half_open_max_calls=1,
        )
        critical_breaker = self.module.CircuitBreaker(policy)
        non_critical_breaker = self.module.CircuitBreaker(policy)

        def fail():
            raise TimeoutError("critical dependency failure")

        with self.assertRaises(TimeoutError):
            critical_breaker.call(fail)
        self.assertEqual(critical_breaker.state, self.module.CircuitState.OPEN)
        self.assertEqual(non_critical_breaker.call(lambda: "healthy"), "healthy")
        self.assertEqual(non_critical_breaker.state, self.module.CircuitState.CLOSED)

    def test_retry_policy_uses_bounded_exponential_backoff_and_injected_jitter(self):
        samples = iter((0.0, 0.5, 1.0))
        policy = self.module.RetryPolicy(
            max_attempts=4,
            base_delay_seconds=2.0,
            max_delay_seconds=5.0,
            jitter_ratio=0.5,
            jitter_source=lambda: next(samples),
        )
        self.assertEqual(policy.delay_for_attempt(1), 1.0)
        self.assertEqual(policy.delay_for_attempt(2), 4.0)
        self.assertEqual(policy.delay_for_attempt(3), 5.0)
        with self.assertRaises(ValueError):
            policy.delay_for_attempt(4)

    def test_retry_run_retries_only_explicitly_classified_transient_errors(self):
        attempts = 0
        sleeps = []
        policy = self.module.RetryPolicy(
            max_attempts=3,
            base_delay_seconds=1.0,
            max_delay_seconds=2.0,
            jitter_ratio=0.0,
            jitter_source=lambda: 0.5,
        )

        def operation():
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise TimeoutError("transient")
            return "delivered"

        result = policy.run(
            operation,
            retryable=lambda error: isinstance(error, TimeoutError),
            sleep=sleeps.append,
        )
        self.assertEqual(result, "delivered")
        self.assertEqual(attempts, 3)
        self.assertEqual(sleeps, [1.0, 2.0])

        permanent_attempts = 0

        def permanent_operation():
            nonlocal permanent_attempts
            permanent_attempts += 1
            raise ValueError("permanent failure")

        with self.assertRaises(ValueError):
            policy.run(
                permanent_operation,
                retryable=lambda error: False,
                sleep=sleeps.append,
            )
        self.assertEqual(permanent_attempts, 1)
        self.assertEqual(sleeps, [1.0, 2.0])

    def test_critical_and_noncritical_bulkheads_are_isolated(self):
        bulkhead = self.module.Bulkhead(critical_limit=1, non_critical_limit=1)
        non_critical = bulkhead.acquire(self.module.WorkloadClass.NON_CRITICAL)
        critical = bulkhead.acquire(self.module.WorkloadClass.CRITICAL)

        with self.assertRaises(self.module.BulkheadFullError):
            bulkhead.acquire(self.module.WorkloadClass.NON_CRITICAL)
        with self.assertRaises(self.module.BulkheadFullError):
            bulkhead.acquire(self.module.WorkloadClass.CRITICAL)

        non_critical.release()
        next_non_critical = bulkhead.acquire(self.module.WorkloadClass.NON_CRITICAL)
        self.assertIsNotNone(next_non_critical)
        next_non_critical.release()
        critical.release()

    def test_executor_releases_bulkhead_permit_between_retry_attempts(self):
        bulkhead = self.module.Bulkhead(critical_limit=1, non_critical_limit=1)
        breaker = self.module.CircuitBreaker(
            self.module.CircuitBreakerPolicy(
                failure_threshold=2,
                reset_timeout_seconds=1.0,
                half_open_success_threshold=1,
                half_open_max_calls=1,
            )
        )
        retry = self.module.RetryPolicy(
            max_attempts=2,
            base_delay_seconds=0.1,
            max_delay_seconds=0.1,
            jitter_ratio=0.0,
            jitter_source=lambda: 0.5,
        )
        executor = self.module.ResilienceExecutor(
            workload=self.module.WorkloadClass.CRITICAL,
            bulkhead=bulkhead,
            circuit_breaker=breaker,
            retry_policy=retry,
        )
        attempts = 0
        sleeps = []

        def operation():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise TimeoutError("transient")
            return "ok"

        self.assertEqual(
            executor.execute(
                operation,
                retryable=lambda error: isinstance(error, TimeoutError),
                sleep=sleeps.append,
            ),
            "ok",
        )
        self.assertEqual(attempts, 2)
        self.assertEqual(sleeps, [0.1])
        self.assertEqual(breaker.state, self.module.CircuitState.CLOSED)

    def test_queue_backpressure_is_bounded_and_preserves_critical_capacity(self):
        queue = self.module.BoundedPriorityQueue(max_items=3, critical_reserve=1)
        self.assertTrue(queue.enqueue(self.item("n-1", "normal-a", 1, self.module.WorkloadClass.NON_CRITICAL, 1)))
        self.assertTrue(queue.enqueue(self.item("n-2", "normal-b", 1, self.module.WorkloadClass.NON_CRITICAL, 2)))
        with self.assertRaises(self.module.BackpressureError):
            queue.enqueue(self.item("n-3", "normal-c", 1, self.module.WorkloadClass.NON_CRITICAL, 3))

        self.assertTrue(queue.enqueue(self.item("c-1", "critical-a", 1, self.module.WorkloadClass.CRITICAL, 4)))
        self.assertEqual(queue.size, 3)
        with self.assertRaises(self.module.BackpressureError):
            queue.enqueue(self.item("c-2", "critical-b", 1, self.module.WorkloadClass.CRITICAL, 5))

    def test_critical_priority_never_reorders_a_source_sequence(self):
        queue = self.module.BoundedPriorityQueue(max_items=5, critical_reserve=1)
        queue.enqueue(self.item("a-1", "source-a", 1, self.module.WorkloadClass.NON_CRITICAL, 1))
        queue.enqueue(self.item("a-2", "source-a", 2, self.module.WorkloadClass.CRITICAL, 2))
        queue.enqueue(self.item("b-1", "source-b", 1, self.module.WorkloadClass.CRITICAL, 3))
        queue.enqueue(self.item("c-1", "source-c", 1, self.module.WorkloadClass.NON_CRITICAL, 4))

        first = queue.take()
        self.assertEqual(first.event_id, "b-1")
        queue.ack(first.event_id)
        second = queue.take()
        self.assertEqual(second.event_id, "a-1")
        queue.ack(second.event_id)
        third = queue.take()
        self.assertEqual(third.event_id, "a-2")
        queue.ack(third.event_id)
        fourth = queue.take()
        self.assertEqual(fourth.event_id, "c-1")
        queue.ack(fourth.event_id)
        self.assertEqual(queue.size, 0)

    def test_retry_and_ack_are_idempotent_for_the_active_dedupe_window(self):
        queue = self.module.BoundedPriorityQueue(max_items=3, critical_reserve=1)
        first = self.item("event-1", "source", 1, self.module.WorkloadClass.NON_CRITICAL, {"sample": 1})
        second = self.item("event-2", "source", 2, self.module.WorkloadClass.CRITICAL, {"sample": 2})
        self.assertTrue(queue.enqueue(first))
        self.assertFalse(queue.enqueue(first))
        queue.enqueue(second)

        claimed = queue.take()
        self.assertEqual(claimed.event_id, "event-1")
        queue.retry(claimed.event_id)
        self.assertEqual(queue.take().event_id, "event-1")
        queue.ack("event-1")
        self.assertFalse(queue.enqueue(first))
        conflicting = self.item("event-1", "source", 1, self.module.WorkloadClass.NON_CRITICAL, {"sample": "changed"})
        with self.assertRaises(self.module.QueueConflictError):
            queue.enqueue(conflicting)
        self.assertEqual(queue.take().event_id, "event-2")

    def test_recovery_rebuilds_without_duplicate_or_reordered_pending_events(self):
        original = self.module.BoundedPriorityQueue(max_items=4, critical_reserve=1)
        items = (
            self.item("a-1", "source-a", 1, self.module.WorkloadClass.NON_CRITICAL, 1),
            self.item("a-2", "source-a", 2, self.module.WorkloadClass.CRITICAL, 2),
            self.item("b-1", "source-b", 1, self.module.WorkloadClass.CRITICAL, 3),
        )
        original.restore(items)
        self.assertEqual(original.take().event_id, "b-1")
        recovery_snapshot = original.snapshot()

        recovered = self.module.BoundedPriorityQueue(max_items=4, critical_reserve=1)
        self.assertEqual(recovered.restore(recovery_snapshot), 3)
        for item in recovery_snapshot:
            self.assertFalse(recovered.enqueue(item))

        delivered = []
        while True:
            item = recovered.take()
            if item is None:
                break
            delivered.append(item.event_id)
            recovered.ack(item.event_id)
        self.assertEqual(delivered, ["b-1", "a-1", "a-2"])

    def test_restore_is_atomic_when_the_durable_snapshot_exceeds_capacity(self):
        queue = self.module.BoundedPriorityQueue(max_items=2, critical_reserve=1)
        snapshot = (
            self.item("n-1", "source-a", 1, self.module.WorkloadClass.NON_CRITICAL, 1),
            self.item("n-2", "source-b", 1, self.module.WorkloadClass.NON_CRITICAL, 2),
        )
        with self.assertRaises(self.module.BackpressureError):
            queue.restore(snapshot)
        self.assertEqual(queue.size, 0)


class GatewayResilienceTests(ResilienceContract, unittest.TestCase):
    module = gateway_resilience


class CentralResilienceTests(ResilienceContract, unittest.TestCase):
    module = central_resilience


if __name__ == "__main__":
    unittest.main()
