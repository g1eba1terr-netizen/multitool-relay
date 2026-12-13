import unittest
from unittest.mock import Mock

from relay_opencode_quota import read_quota


class OpenCodeQuotaTests(unittest.TestCase):
    def test_no_console_or_budget_only(self):
        for data in (None, {"budgets": [{"spent": 33, "limit": 100}]}):
            get = Mock(return_value=data)
            self.assertEqual(read_quota(get), {"quota": [], "warning": "no_linked_plan"})
            get.assert_called_once_with("experimental/usage/limits")

    def test_go_only_percent_used_and_millis(self):
        meter = dict(limited=False, percent=23.5, resetsAt=4102444800123)
        data = dict(workspace={"id": "private"}, go=dict(
            rolling=meter, weekly=dict(meter, limited=True), monthly=dict(meter, percent=0)))
        result = read_quota(lambda _: data)
        self.assertEqual([w["remaining"] for w in result["quota"]], [76.5, 0, 100])
        self.assertEqual([w["minutes"] for w in result["quota"]], [300, 10080, None])
        self.assertEqual(result["quota"][0]["resets"], 4102444800)
        self.assertNotIn("private", str(result))

    def test_bad_meters_and_errors_never_create_fake_balances(self):
        for diff in (dict(percent=True), dict(percent=float("nan")), dict(percent=-1),
                     dict(percent=101), dict(limited="false"), dict(resetsAt=4102444800),
                     dict(resetsAt=1000), dict(resetsAt=float("inf"))):
            meter = dict(limited=False, percent=10, resetsAt=4102444800123)
            meter.update(diff)
            self.assertEqual(read_quota(lambda _: {"go": {"weekly": meter}})["quota"], [])
        for error in (TimeoutError("private"), RuntimeError("private")):
            result = read_quota(Mock(side_effect=error))
            self.assertEqual(result, dict(quota=[], warning="opencode_unavailable"))
