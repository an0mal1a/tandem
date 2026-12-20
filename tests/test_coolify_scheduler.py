from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from coolify_scheduler import claim_slot, due_slots


TZ = ZoneInfo("Europe/Madrid")


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 21, 9, 0, tzinfo=TZ), [("run", "2026-12-21")]),
        (datetime(2026, 12, 21, 9, 30, tzinfo=TZ), [("worker", "2026-12-21-09")]),
        (datetime(2026, 12, 26, 20, 30, tzinfo=TZ), [("worker", "2026-12-26-20")]),
        (datetime(2026, 12, 21, 21, 30, tzinfo=TZ), []),
        (datetime(2026, 12, 22, 9, 0, tzinfo=TZ), []),
    ],
)
def test_due_slots_follow_documented_schedule(now, expected):
    assert due_slots(now) == expected


def test_due_slots_require_timezone():
    with pytest.raises(ValueError, match="timezone-aware"):
        due_slots(datetime(2026, 12, 21, 9, 0))


def test_claim_slot_is_idempotent(tmp_path: Path):
    state_path = tmp_path / "scheduler.sqlite3"

    assert claim_slot(state_path, "run", "2026-12-21")
    assert not claim_slot(state_path, "run", "2026-12-21")
    assert claim_slot(state_path, "run", "2026-12-28")
