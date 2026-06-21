from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import MonitorConfig
from .models import (
    GDP,
    HOME_AWAY_VALUES,
    PERIOD_TYPES,
    TDP,
    DutyPeriod,
)
from .travel import TravelRouteError, calculate_tdp_window_between_markets


class IngestError(ValueError):
    """Raised when an input CSV row cannot be converted into a duty period."""


REQUIRED_COLUMNS = {
    "team",
    "period_type",
    "start_datetime",
    "end_datetime",
    "start_timezone",
    "end_timezone",
}


OPTIONAL_COLUMNS = {
    "period_id",
    "opponent",
    "home_away",
    "host_city",
    "origin_city",
    "destination_city",
    "notes",
}


def load_team_directory(
    directory: str | Path, config: MonitorConfig
) -> list[DutyPeriod]:
    data_dir = Path(directory)
    if not data_dir.exists():
        raise IngestError(f"Input directory does not exist: {data_dir}")
    if not data_dir.is_dir():
        raise IngestError(f"Input path is not a directory: {data_dir}")

    periods: list[DutyPeriod] = []
    for csv_path in sorted(data_dir.glob("*.csv")):
        periods.extend(load_team_csv(csv_path, config))
    if not periods:
        raise IngestError(f"No CSV files found in {data_dir}")
    return periods


def load_team_csv(path: str | Path, config: MonitorConfig) -> list[DutyPeriod]:
    csv_path = Path(path)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise IngestError(f"{csv_path} is empty.")
        _validate_columns(csv_path, reader.fieldnames)
        rows = [
            (row_number, row)
            for row_number, row in enumerate(reader, start=2)
            if any((value or "").strip() for value in row.values())
        ]
    return _rows_to_periods(rows, csv_path, config)


def _validate_columns(path: Path, fieldnames: list[str]) -> None:
    normalized = {field.strip() for field in fieldnames}
    missing = sorted(REQUIRED_COLUMNS - normalized)
    if missing:
        raise IngestError(f"{path} is missing required columns: {', '.join(missing)}")


def _rows_to_periods(
    rows: list[tuple[int, dict[str, str]]],
    source_file: Path,
    config: MonitorConfig,
) -> list[DutyPeriod]:
    periods: list[DutyPeriod | None] = [None] * len(rows)

    for index, (row_number, row) in enumerate(rows):
        if _row_period_type(row, source_file, row_number) != TDP:
            periods[index] = _row_to_period(row, row_number, source_file, config)

    for index, (row_number, row) in enumerate(rows):
        if _row_period_type(row, source_file, row_number) != TDP:
            continue
        previous_period = _previous_period(periods, index)
        next_period = _next_period(periods, index, source_file, row_number)
        tdp_window = _tdp_window_for_row(
            row=row,
            row_number=row_number,
            source_file=source_file,
            config=config,
            previous_period=previous_period,
            next_period=next_period,
        )
        periods[index] = _row_to_period(
            row,
            row_number,
            source_file,
            config,
            tdp_window=tdp_window,
        )

    return [period for period in periods if period is not None]


def _row_to_period(
    row: dict[str, str],
    row_number: int,
    source_file: Path,
    config: MonitorConfig,
    tdp_window: tuple[datetime, datetime] | None = None,
) -> DutyPeriod:
    cleaned = {key.strip(): (value or "").strip() for key, value in row.items()}
    team = _required(cleaned, "team", source_file, row_number).upper()
    period_type = _required(cleaned, "period_type", source_file, row_number).upper()

    if period_type not in PERIOD_TYPES:
        raise IngestError(
            f"{source_file}:{row_number} has unknown period_type '{period_type}'. "
            f"Expected one of: {', '.join(sorted(PERIOD_TYPES))}"
        )
    if config.valid_teams and team not in config.valid_teams:
        raise IngestError(f"{source_file}:{row_number} has unknown team '{team}'.")

    opponent = _optional(cleaned, "opponent")
    if opponent:
        opponent = opponent.upper()
        if config.valid_teams and opponent not in config.valid_teams:
            raise IngestError(
                f"{source_file}:{row_number} has unknown opponent '{opponent}'."
            )

    home_away = _optional(cleaned, "home_away")
    if home_away:
        home_away = home_away.upper()
    if period_type == GDP:
        _validate_game_fields(source_file, row_number, opponent, home_away, cleaned)
    elif home_away and home_away not in HOME_AWAY_VALUES:
        raise IngestError(
            f"{source_file}:{row_number} has invalid home_away '{home_away}'."
        )

    origin_city = _optional(cleaned, "origin_city")
    destination_city = _optional(cleaned, "destination_city")
    if period_type == TDP:
        _validate_travel_fields(source_file, row_number, origin_city, destination_city)

    start_timezone_name = _required(cleaned, "start_timezone", source_file, row_number)
    end_timezone_name = _required(cleaned, "end_timezone", source_file, row_number)

    if period_type == TDP:
        if tdp_window is None:
            raise IngestError(
                f"{source_file}:{row_number} TDP rows require route context."
            )
        start_utc, end_utc = tdp_window
        start_zone = _parse_timezone(start_timezone_name, source_file, row_number)
        end_zone = _parse_timezone(end_timezone_name, source_file, row_number)
        start = start_utc.astimezone(start_zone)
        end = end_utc.astimezone(end_zone)
    else:
        start = _parse_local_datetime(
            _required(cleaned, "start_datetime", source_file, row_number),
            start_timezone_name,
            source_file,
            row_number,
        )
        end = _parse_local_datetime(
            _required(cleaned, "end_datetime", source_file, row_number),
            end_timezone_name,
            source_file,
            row_number,
        )
        start_utc = start.astimezone(UTC)
        end_utc = end.astimezone(UTC)

    if end_utc < start_utc:
        raise IngestError(
            f"{source_file}:{row_number} end_datetime must be after start_datetime."
        )

    buffer_config = config.buffer_for(team, period_type)
    effective_start = start_utc - timedelta(minutes=buffer_config.pre_minutes)
    effective_end = end_utc + timedelta(minutes=buffer_config.post_minutes)
    adp_minutes = int((effective_end - effective_start).total_seconds() // 60)

    period_id = _optional(cleaned, "period_id") or _generate_period_id(
        team,
        period_type,
        start,
        row_number,
    )

    return DutyPeriod(
        team=team,
        period_id=period_id,
        period_type=period_type,
        start=start,
        end=end,
        start_utc=start_utc,
        end_utc=end_utc,
        effective_start_utc=effective_start,
        effective_end_utc=effective_end,
        adp_minutes=adp_minutes,
        buffer_pre_minutes=buffer_config.pre_minutes,
        buffer_post_minutes=buffer_config.post_minutes,
        start_timezone=start_timezone_name,
        end_timezone=end_timezone_name,
        opponent=opponent,
        home_away=home_away,
        host_city=_optional(cleaned, "host_city"),
        origin_city=origin_city,
        destination_city=destination_city,
        notes=_optional(cleaned, "notes"),
        source_file=source_file,
        source_row=row_number,
    )


def _validate_game_fields(
    source_file: Path,
    row_number: int,
    opponent: str | None,
    home_away: str | None,
    row: dict[str, str],
) -> None:
    if not opponent:
        raise IngestError(f"{source_file}:{row_number} GDP rows require opponent.")
    if home_away not in HOME_AWAY_VALUES:
        raise IngestError(
            f"{source_file}:{row_number} GDP rows require home_away HOME or AWAY."
        )
    if not _optional(row, "host_city"):
        raise IngestError(f"{source_file}:{row_number} GDP rows require host_city.")


def _validate_travel_fields(
    source_file: Path,
    row_number: int,
    origin_city: str | None,
    destination_city: str | None,
) -> None:
    if not origin_city:
        raise IngestError(f"{source_file}:{row_number} TDP rows require origin_city.")
    if not destination_city:
        raise IngestError(
            f"{source_file}:{row_number} TDP rows require destination_city."
        )


def _tdp_window_for_row(
    *,
    row: dict[str, str],
    row_number: int,
    source_file: Path,
    config: MonitorConfig,
    previous_period: DutyPeriod | None,
    next_period: DutyPeriod,
) -> tuple[datetime, datetime]:
    cleaned = {key.strip(): (value or "").strip() for key, value in row.items()}
    origin_city = _optional(cleaned, "origin_city")
    destination_city = _optional(cleaned, "destination_city")
    _validate_travel_fields(source_file, row_number, origin_city, destination_city)
    if origin_city is None or destination_city is None:
        raise IngestError(
            f"{source_file}:{row_number} TDP rows require origin and destination."
        )

    previous_end_utc = previous_period.end_utc if previous_period is not None else None

    try:
        return calculate_tdp_window_between_markets(
            origin_city,
            destination_city,
            previous_event_end_utc=previous_end_utc,
            next_event_start_utc=next_period.start_utc,
            target_arrival_before_event_minutes=(
                config.travel.target_arrival_before_event_minutes
            ),
        )
    except TravelRouteError as exc:
        raise IngestError(
            f"{source_file}:{row_number} cannot calculate TDP from "
            f"{origin_city!r} to {destination_city!r}: {exc}"
        ) from exc


def _row_period_type(row: dict[str, str], source_file: Path, row_number: int) -> str:
    cleaned = {key.strip(): (value or "").strip() for key, value in row.items()}
    return _required(cleaned, "period_type", source_file, row_number).upper()


def _previous_period(periods: list[DutyPeriod | None], index: int) -> DutyPeriod | None:
    for period in reversed(periods[:index]):
        if period is not None:
            return period
    return None


def _next_period(
    periods: list[DutyPeriod | None],
    index: int,
    source_file: Path,
    row_number: int,
) -> DutyPeriod:
    for period in periods[index + 1 :]:
        if period is not None:
            return period
    raise IngestError(
        f"{source_file}:{row_number} TDP rows require a following scheduled event."
    )


def _parse_local_datetime(
    value: str, timezone_name: str, source_file: Path, row_number: int
) -> datetime:
    try:
        naive = datetime.fromisoformat(value)
    except ValueError as exc:
        raise IngestError(
            f"{source_file}:{row_number} has invalid datetime '{value}'. "
            "Use 'YYYY-MM-DD HH:MM' or ISO 8601."
        ) from exc
    if naive.tzinfo is not None:
        raise IngestError(
            f"{source_file}:{row_number} datetime '{value}' must not include timezone; "
            "use start_timezone/end_timezone columns."
        )
    zone = _parse_timezone(timezone_name, source_file, row_number)
    return naive.replace(tzinfo=zone)


def _parse_timezone(timezone_name: str, source_file: Path, row_number: int) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise IngestError(
            f"{source_file}:{row_number} has unknown timezone '{timezone_name}'."
        ) from exc


def _required(
    row: dict[str, str], field: str, source_file: Path, row_number: int
) -> str:
    value = _optional(row, field)
    if not value:
        raise IngestError(
            f"{source_file}:{row_number} is missing required field '{field}'."
        )
    return value


def _optional(row: dict[str, str], field: str) -> str | None:
    value = row.get(field)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _generate_period_id(
    team: str, period_type: str, start: datetime, row_number: int
) -> str:
    timestamp = start.strftime("%Y%m%d_%H%M")
    return f"{team}_{timestamp}_{period_type}_{row_number:03d}"
