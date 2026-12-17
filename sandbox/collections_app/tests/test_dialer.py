from datetime import datetime

from collectly.services.dialer import is_call_allowed, load_policy


def test_policy_file_is_valid():
    policy = load_policy()
    assert policy["window_start"] < policy["window_end"]


def test_call_allowed_inside_window():
    assert is_call_allowed(datetime(2026, 12, 10, 18, 59))[0] is True


def test_call_blocked_at_and_after_seven_pm():
    assert is_call_allowed(datetime(2026, 12, 10, 19, 0)) == (False, "OUTSIDE_CALLING_WINDOW")
    assert is_call_allowed(datetime(2026, 12, 10, 19, 30)) == (False, "OUTSIDE_CALLING_WINDOW")


def test_call_blocked_before_eight_am():
    assert is_call_allowed(datetime(2026, 12, 10, 7, 59))[0] is False


def test_blocked_date():
    assert is_call_allowed(datetime(2026, 12, 25, 11, 0)) == (False, "BLOCKED_DATE")
