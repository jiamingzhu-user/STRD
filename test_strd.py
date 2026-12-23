import unittest
from dataclasses import replace

from example import synthetic_service, synthetic_trace
from replay import Arrival, replay
from strd import Backlog, Dispatcher, ObservedQueue, Profile, admit, cost, mismatch


A = Profile("A", 2, 3, 0.02, 0.05, 0.4, 0.8)
B = replace(A, deployment="B")


class AdmissionTests(unittest.TestCase):
    def test_inclusive_boundaries(self):
        for tier, oom, inf, validity in [
            ("Light", 0.10, 0.20, 0.30),
            ("Medium", 0.05, 0.10, 0.40),
            ("Heavy", 0.02, 0.05, 0.40),
        ]:
            with self.subTest(tier=tier):
                p = replace(A, oom=oom, infeasible=inf, validity=validity)
                self.assertEqual(admit([p], tier), [p])
                self.assertFalse(admit([replace(p, oom=oom + 0.001)], tier))
                self.assertFalse(admit([replace(p, infeasible=inf + 0.001)], tier))
                self.assertFalse(admit([replace(p, validity=validity - 0.001)], tier))

    def test_specificity_and_compatibility(self):
        coarse = replace(B, level=1)
        self.assertEqual(admit([coarse], "Heavy"), [coarse])
        self.assertEqual(admit([coarse, A], "Heavy"), [A])
        self.assertFalse(admit([coarse, replace(A, validity=0.1)], "Heavy"))
        self.assertFalse(admit([replace(A, compatible=False)], "Light"))

    def test_default_must_pass(self):
        dispatcher = Dispatcher()
        invalid = replace(A, validity=0)
        with self.assertRaises(ValueError):
            dispatcher.dispatch("job", 0, "Light", [invalid], default=invalid)
        self.assertEqual(dispatcher.dispatch("job", 0, "Light", [invalid], default=B), B)

    def test_tie_preserves_rank(self):
        self.assertEqual(Dispatcher().dispatch("job", 0, "Heavy", [B, A]), B)
        with self.assertRaises(ValueError):
            admit([A, A], "Heavy")


class DispatchTests(unittest.TestCase):
    def test_overrun_and_fifo_handover(self):
        q = ObservedQueue()
        q.commit("first", 1, 2)
        q.commit("next", 2, 5)
        self.assertEqual(q.state(6), Backlog(2, 5))
        with self.assertRaises(ValueError):
            q.complete("next", 6)
        q.complete("first", 7)
        self.assertEqual(q.state(8), Backlog(1, 4))
        q.complete("next", 9)
        self.assertEqual(q.state(9), Backlog(0, 0))

    def test_scores(self):
        self.assertEqual(mismatch(100, Backlog(0, 0)), 0)
        self.assertEqual(mismatch(1, Backlog(4, 8)), 0)
        state = Backlog(4, 4)
        self.assertEqual(mismatch(A.mean, state), 2)
        base = 4 + 3 + 0.6 + 1.5 + 30 - 140
        self.assertAlmostEqual(cost(A, state, "STRD-noIso"), base)
        self.assertAlmostEqual(cost(A, state), base + 3.6)
        self.assertAlmostEqual(cost(A, state, "SEW-fb"), 6)

    def test_completion_precedes_simultaneous_arrival(self):
        arrivals = [Arrival("x", 0, "Light", (A,)), Arrival("y", 1, "Light", (A, B))]
        decisions = replay(arrivals, lambda key, dep: 1)
        self.assertEqual([r.deployment for r in decisions], ["A", "A"])
        self.assertEqual(decisions[-1].wait, 0)

    def test_only_chosen_services_and_no_future_feedback(self):
        events = [Arrival("x", 0, "Light", (A,)), Arrival("y", 1, "Light", (A, B))]
        for first_duration in (1.01, 1000):
            calls = []

            def service(key, dep):
                calls.append((key, dep))
                return first_duration if key == "x" else 2

            results = replay(events, service)
            self.assertEqual(calls, [("x", "A"), ("y", "B")])
            self.assertEqual(results[-1].response, 2)

    def test_demo(self):
        for policy in ("STRD", "STRD-noIso", "SEW-fb"):
            results = replay(synthetic_trace(), synthetic_service, policy)
            expected = ("ABA", [0, 0, 0]) if policy == "STRD" else ("AAA", [0, 1, 10])
            self.assertEqual(("".join(r.deployment for r in results),
                              [r.wait for r in results]), expected)

    def test_malformed_trace(self):
        event = Arrival("x", 1, "Light", (A,))
        for bad in (event, replace(event, event_id="y", time=0)):
            with self.assertRaises(ValueError):
                replay([event, bad], synthetic_service)
        with self.assertRaises(ValueError):
            replay([event], lambda key, dep: float("nan"))


if __name__ == "__main__":
    unittest.main()
