from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


GDP = "GDP"
TDP = "TDP"
PERIOD_TYPES = {GDP, TDP}
HOME_AWAY_VALUES = {"HOME", "AWAY"}


@dataclass(frozen=True)
class BufferConfig:
    pre_minutes: int
    post_minutes: int


@dataclass(frozen=True)
class DutyPeriod:
    team: str
    period_id: str
    period_type: str
    start: datetime
    end: datetime
    start_utc: datetime
    end_utc: datetime
    effective_start_utc: datetime
    effective_end_utc: datetime
    adp_minutes: int
    buffer_pre_minutes: int
    buffer_post_minutes: int
    start_timezone: str = ""
    end_timezone: str = ""
    opponent: str | None = None
    home_away: str | None = None
    host_city: str | None = None
    origin_city: str | None = None
    destination_city: str | None = None
    notes: str | None = None
    source_file: Path | None = None
    source_row: int | None = None

    @property
    def duty_date(self) -> str:
        return self.start.date().isoformat()


@dataclass(frozen=True)
class Flag:
    code: str
    team: str
    period_id: str
    message: str
    period_type: str | None = None
    related_period_ids: list[str] = field(default_factory=list)
    source_file: Path | None = None
    source_row: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
