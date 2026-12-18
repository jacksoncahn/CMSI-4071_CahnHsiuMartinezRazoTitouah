import unittest
from dataclasses import FrozenInstanceError

from src.scheduler.models import Priority
from src.demo_exclusive.models import MockSimulationJob
from src.scheduler.queue_manager import PriorityJobQueue
from tests.helpers import entry, job


class PriorityQueueTests(unittest.TestCase):
    def test_high_then_normal_then_low_even_when_submitted_later(self):
        queue = PriorityJobQueue()
        low = job(1, priority=1)
        normal = job(2)
        high = job(3, priority=3, submitted_at="2026-01-02T00:00:00Z")
        for item in (low, normal, high):
            self.assertTrue(queue.add(item))
        self.assertEqual([queue.pop(), queue.pop(), queue.pop()], [high, normal, low])

    def test_equal_priority_uses_submission_order_even_if_loaded_out_of_order(self):
        queue = PriorityJobQueue()
        first = job(9, submitted_at="2026-01-01T10:00:00Z")
        second = job(1, submitted_at="2026-01-01T12:00:00Z")
        queue.add(second)
        queue.add(first)
        self.assertEqual([queue.pop(), queue.pop()], [first, second])

    def test_identical_timestamps_use_stable_insertion_order(self):
        queue = PriorityJobQueue()
        items = [job(9), job(4), job(1)]
        for item in items:
            queue.add(item)
        self.assertEqual([queue.pop() for _ in items], items)

    def test_duplicate_ids_are_rejected_before_and_after_pop(self):
        queue = PriorityJobQueue()
        first = job()
        queue.add(first)
        self.assertFalse(queue.add(job(priority=3)))
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue.pop(), first)
        self.assertFalse(queue.add(job()))
        self.assertEqual(len(queue), 0)

    def test_peek_count_membership_and_empty_queue(self):
        queue = PriorityJobQueue()
        self.assertIsNone(queue.peek())
        self.assertIsNone(queue.pop())
        item = job()
        queue.add(item)
        self.assertIn(item.id, queue)
        self.assertEqual(queue.peek(), item)
        self.assertEqual(len(queue), 1)
        queue.pop()
        self.assertNotIn(item.id, queue)
        self.assertEqual(len(queue), 0)

    def test_normal_priority_is_default_and_job_is_immutable(self):
        data = entry()
        del data["priority"]
        item = MockSimulationJob.from_mock_entry(data)
        self.assertEqual(item.priority, Priority.NORMAL)
        with self.assertRaises(FrozenInstanceError):
            item.priority = Priority.HIGH


if __name__ == "__main__":
    unittest.main()
