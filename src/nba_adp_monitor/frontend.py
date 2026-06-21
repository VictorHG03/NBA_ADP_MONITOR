from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Any, Iterable

from .config import MonitorConfig
from .models import GDP, TDP, DutyPeriod, Flag
from .travel import (
    NBA_ARENA_COORDINATES,
    calculate_adp_duration,
    calculate_tdp_breakdown_between_markets,
)


def summarize_periods(periods: list[DutyPeriod]) -> dict[str, Any]:
    if not periods:
        return {
            "period_count": 0,
            "team_count": 0,
            "gdp_count": 0,
            "tdp_count": 0,
            "average_adp_minutes": 0,
            "average_adp_hhmmss": "00:00:00",
            "start_date": None,
            "end_date": None,
        }

    type_counts = Counter(period.period_type for period in periods)
    starts = [period.start for period in periods]
    ends = [period.end for period in periods]
    average_adp_minutes = round(mean(period.adp_minutes for period in periods))

    return {
        "period_count": len(periods),
        "team_count": len({period.team for period in periods}),
        "gdp_count": type_counts.get("GDP", 0),
        "tdp_count": type_counts.get("TDP", 0),
        "average_adp_minutes": average_adp_minutes,
        "average_adp_hhmmss": format_minutes_as_hhmmss(average_adp_minutes),
        "start_date": min(starts).date().isoformat(),
        "end_date": max(ends).date().isoformat(),
    }


def period_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    ordered = sorted(periods, key=lambda period: (period.start_utc, period.team))
    return [
        {
            "team": period.team,
            "period_id": period.period_id,
            "type": period.period_type,
            "start": _format_datetime(period.start),
            "end": _format_datetime(period.end),
            "adp_minutes": period.adp_minutes,
            "adp": format_minutes_as_hhmmss(period.adp_minutes),
            "pre_buffer": period.buffer_pre_minutes,
            "pre_buffer_hhmmss": format_minutes_as_hhmmss(period.buffer_pre_minutes),
            "post_buffer": period.buffer_post_minutes,
            "post_buffer_hhmmss": format_minutes_as_hhmmss(period.buffer_post_minutes),
            "opponent": period.opponent or "",
            "home_away": period.home_away or "",
            "host_city": period.host_city or "",
            "origin_city": period.origin_city or "",
            "destination_city": period.destination_city or "",
            "source": _format_source(period),
        }
        for period in ordered
    ]


def travel_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    tdp_periods = [period for period in periods if period.period_type == "TDP"]
    ordered = sorted(tdp_periods, key=lambda period: (period.start_utc, period.team))
    rows: list[dict[str, Any]] = []

    for period in ordered:
        origin_city = period.origin_city or ""
        destination_city = period.destination_city or ""
        breakdown = calculate_tdp_breakdown_between_markets(
            origin_city,
            destination_city,
        )
        adp_duration = calculate_adp_duration(
            breakdown.tdp_duration,
            pre_minutes=period.buffer_pre_minutes,
            post_minutes=period.buffer_post_minutes,
        )
        flight_minutes = int(breakdown.flight_duration.total_seconds() // 60)
        penalty_minutes = int(breakdown.penalty_duration.total_seconds() // 60)
        taxi_minutes = int(breakdown.taxi_duration.total_seconds() // 60)
        tdp_minutes = int(breakdown.tdp_duration.total_seconds() // 60)
        rows.append(
            {
                "team": period.team,
                "period_id": period.period_id,
                "start": _format_datetime(period.start),
                "end": _format_datetime(period.end),
                "origin_city": origin_city,
                "destination_city": destination_city,
                "distance_miles": round(breakdown.distance_miles, 1),
                "flight_minutes": flight_minutes,
                "flight": _format_timedelta(breakdown.flight_duration),
                "penalty_minutes": penalty_minutes,
                "penalty": _format_timedelta(breakdown.penalty_duration),
                "taxi_minutes": taxi_minutes,
                "taxi": _format_timedelta(breakdown.taxi_duration),
                "tdp_minutes": tdp_minutes,
                "tdp": _format_timedelta(breakdown.tdp_duration),
                "adp_minutes": period.adp_minutes,
                "adp": _format_timedelta(adp_duration),
                "pre_buffer": period.buffer_pre_minutes,
                "post_buffer": period.buffer_post_minutes,
                "source": _format_source(period),
            }
        )

    return rows


def team_mileage_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    all_teams = sorted(NBA_ARENA_COORDINATES)
    rows: list[dict[str, Any]] = []

    for team in all_teams:
        total_miles = 0.0
        route_count = 0
        for other in all_teams:
            if team == other:
                continue
            breakdown = calculate_tdp_breakdown_between_markets(team, other)
            total_miles += breakdown.distance_miles
            route_count += 1

        rows.append(
            {
                "team": team,
                "route_count": route_count,
                "total_miles": round(total_miles, 1),
                "avg_miles": round(total_miles / route_count, 1) if route_count else 0.0,
            }
        )

    return sorted(rows, key=lambda row: row["total_miles"], reverse=True)


def team_tdp_summary_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    by_team: dict[str, list[DutyPeriod]] = {}
    for period in periods:
        by_team.setdefault(period.team, []).append(period)

    rows: list[dict[str, Any]] = []
    for team, team_periods in sorted(by_team.items()):
        tdp_periods = [
            period for period in team_periods if period.period_type == TDP
        ]
        tdp_minutes = [_calculated_tdp_minutes(period) for period in tdp_periods]
        total_minutes = sum(tdp_minutes)
        average_minutes = round(mean(tdp_minutes)) if tdp_minutes else 0
        rows.append(
            {
                "team": team,
                "tdp_count": len(tdp_periods),
                "total_tdp_minutes": total_minutes,
                "total_tdp_hours": round(total_minutes / 60, 1),
                "total_tdp": format_minutes_as_hhmmss(total_minutes),
                "average_tdp_minutes": average_minutes,
                "average_tdp_hours": round(average_minutes / 60, 1),
                "average_tdp": format_minutes_as_hhmmss(average_minutes),
            }
        )

    return rows


def team_free_day_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    by_team: dict[str, list[DutyPeriod]] = {}
    for period in periods:
        by_team.setdefault(period.team, []).append(period)

    rows: list[dict[str, Any]] = []
    for team, team_periods in sorted(by_team.items()):
        adp_dates = {
            adp_date
            for period in team_periods
            for adp_date in _period_adp_dates(period)
        }
        if not adp_dates:
            continue

        season_start = min(adp_dates)
        season_end = max(adp_dates)
        season_days = (season_end - season_start).days + 1
        adp_day_count = len(adp_dates)
        free_day_count = season_days - adp_day_count
        rows.append(
            {
                "team": team,
                "season_start": season_start.isoformat(),
                "season_end": season_end.isoformat(),
                "season_days": season_days,
                "adp_day_count": adp_day_count,
                "free_day_count": free_day_count,
                "free_day_share": round(free_day_count / season_days * 100, 1),
            }
        )

    return rows


def team_free_day_streak_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    by_team: dict[str, list[DutyPeriod]] = {}
    for period in periods:
        by_team.setdefault(period.team, []).append(period)

    rows: list[dict[str, Any]] = []
    for team, team_periods in sorted(by_team.items()):
        adp_dates = {
            adp_date
            for period in team_periods
            for adp_date in _period_adp_dates(period)
        }
        if not adp_dates:
            continue

        season_dates = set(_date_range(min(adp_dates), max(adp_dates)))
        free_dates = sorted(season_dates - adp_dates)
        streaks = _consecutive_date_streaks(free_dates)
        if not streaks:
            rows.append(
                {
                    "team": team,
                    "free_start_date": "",
                    "free_end_date": "",
                    "consecutive_free_days": 0,
                    "free_day_count": 0,
                    "season_days": len(season_dates),
                }
            )
            continue

        max_days = max(len(streak) for streak in streaks)
        for streak in streaks:
            if len(streak) != max_days:
                continue
            rows.append(
                {
                    "team": team,
                    "free_start_date": streak[0].isoformat(),
                    "free_end_date": streak[-1].isoformat(),
                    "consecutive_free_days": len(streak),
                    "free_day_count": len(free_dates),
                    "season_days": len(season_dates),
                }
            )

    return sorted(
        rows,
        key=lambda row: (
            -row["consecutive_free_days"],
            row["team"],
            row["free_start_date"],
        ),
    )


def gdp_finish_time_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    by_team: dict[str, list[DutyPeriod]] = {}
    for period in periods:
        by_team.setdefault(period.team, []).append(period)

    rows: list[dict[str, Any]] = []
    for team, team_periods in sorted(by_team.items()):
        finish_minutes = [
            _late_clock_minutes(period.end)
            for period in team_periods
            if period.period_type == GDP
        ]
        if not finish_minutes:
            continue

        finish_counts = Counter(finish_minutes)
        modal_finish_minutes, finish_count = sorted(
            finish_counts.items(), key=lambda item: (-item[1], item[0])
        )[0]
        rows.append(
            {
                "team": team,
                "finish_time": _format_clock_minutes(modal_finish_minutes),
                "finish_minutes": modal_finish_minutes,
                "finish_hours": round(modal_finish_minutes / 60, 2),
                "finish_count": finish_count,
                "gdp_count": len(finish_minutes),
                "finish_share": round(finish_count / len(finish_minutes) * 100, 1),
            }
        )

    return rows


def gdp_finish_time_distribution_rows(
    periods: list[DutyPeriod],
    bucket_minutes: int = 30,
) -> list[dict[str, Any]]:
    by_team: dict[str, list[DutyPeriod]] = {}
    for period in periods:
        if period.period_type == GDP:
            by_team.setdefault(period.team, []).append(period)

    rows: list[dict[str, Any]] = []
    for team, team_periods in sorted(by_team.items()):
        finish_minutes = [_late_clock_minutes(period.end) for period in team_periods]
        if not finish_minutes:
            continue

        bucket_counts = Counter(
            _bucket_minutes(minutes, bucket_minutes) for minutes in finish_minutes
        )
        average_finish_minutes = round(mean(finish_minutes))
        latest_finish_minutes = max(finish_minutes)
        for bucket, finish_count in sorted(bucket_counts.items()):
            rows.append(
                {
                    "team": team,
                    "finish_time_bucket": _format_clock_minutes(bucket),
                    "finish_bucket_minutes": bucket,
                    "finish_bucket_hours": round(bucket / 60, 2),
                    "finish_count": finish_count,
                    "gdp_count": len(finish_minutes),
                    "finish_share": round(
                        finish_count / len(finish_minutes) * 100,
                        1,
                    ),
                    "average_finish_time": _format_clock_minutes(
                        average_finish_minutes
                    ),
                    "average_finish_minutes": average_finish_minutes,
                    "latest_finish_time": _format_clock_minutes(
                        latest_finish_minutes
                    ),
                    "latest_finish_minutes": latest_finish_minutes,
                }
            )

    return rows


def home_away_game_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    by_team: dict[str, Counter[str]] = {}
    for period in periods:
        if period.period_type != GDP:
            continue
        by_team.setdefault(period.team, Counter())[period.home_away or ""] += 1

    rows: list[dict[str, Any]] = []
    for team, counts in sorted(by_team.items()):
        for home_away in ("HOME", "AWAY"):
            rows.append(
                {
                    "team": team,
                    "home_away": home_away,
                    "game_count": counts.get(home_away, 0),
                }
            )

    return rows


def rule_rows(config: MonitorConfig) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, rule in sorted(config.rules.items()):
        rows.append(
            {
                "rule": name,
                "status": "enabled" if rule.enabled else "disabled",
                "parameters": ", ".join(
                    f"{key}={value}" for key, value in sorted(rule.params.items())
                ),
            }
        )
    return rows


def buffer_rows(config: MonitorConfig) -> list[dict[str, Any]]:
    return [
        {
            "scope": "default",
            "team": "ALL",
            "period_type": period_type,
            "pre_minutes": buffer.pre_minutes,
            "post_minutes": buffer.post_minutes,
            "pre": format_minutes_as_hhmmss(buffer.pre_minutes),
            "post": format_minutes_as_hhmmss(buffer.post_minutes),
        }
        for period_type, buffer in sorted(config.default_buffers.items())
    ]


def filter_period_rows(
    rows: list[dict[str, Any]],
    teams: list[str],
    period_types: list[str],
) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if (not teams or row["team"] in teams)
        and (not period_types or row["type"] in period_types)
    ]


def summarize_evaluation(
    flags: list[Flag], periods: list[DutyPeriod]
) -> dict[str, Any]:
    affected_period_ids = {flag.period_id for flag in flags}
    related_period_ids = {
        related_id for flag in flags for related_id in flag.related_period_ids
    }

    return {
        "flag_count": len(flags),
        "rule_count": len({flag.code for flag in flags}),
        "affected_team_count": len({flag.team for flag in flags}),
        "affected_period_count": len(affected_period_ids),
        "related_period_count": len(related_period_ids),
        "clean_period_count": len(periods) - len(affected_period_ids),
        "flags_by_code": dict(Counter(flag.code for flag in flags)),
        "flags_by_team": dict(Counter(flag.team for flag in flags)),
    }


def flag_rows(flags: list[Flag]) -> list[dict[str, Any]]:
    return [
        {
            "flag_id": _flag_id(index, flag),
            "rule_code": flag.code,
            "affected_team": flag.team,
            "affected_period": flag.period_id,
            "affected_period_type": flag.period_type or "",
            "related_periods": ", ".join(flag.related_period_ids),
            "observed": _metadata_first(
                flag.metadata,
                ("observed_minutes", "observed_days", "observed_end_minutes"),
            ),
            "limit": _metadata_first(flag.metadata, ("limit_minutes", "limit_days")),
            "window": _metadata_first(flag.metadata, ("window_hours",)),
            "message": flag.message,
            "metadata_detail": _format_metadata(flag.metadata),
            "source": _format_flag_source(flag),
        }
        for index, flag in enumerate(flags)
    ]


def period_rows_for_evaluation(
    periods: list[DutyPeriod],
    flags: list[Flag],
    selected_code: str | None = None,
    selected_flag_id: str | None = None,
    selected_codes: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    selected_flags = _selected_flags(
        flags,
        selected_code,
        selected_flag_id,
        selected_codes,
    )
    affected_ids = {flag.period_id for flag in selected_flags}
    related_ids = {
        related_id for flag in selected_flags for related_id in flag.related_period_ids
    }
    affected_summaries = _affected_flag_summaries(selected_flags)
    related_summaries = _related_flag_summaries(selected_flags)

    rows = period_rows(periods)
    for row in rows:
        period_id = row["period_id"]
        if period_id in affected_ids:
            row["evaluation_status"] = "affected"
        elif period_id in related_ids:
            row["evaluation_status"] = "related"
        else:
            row["evaluation_status"] = "clear"
        row["affected_flags"] = affected_summaries.get(period_id, [])
        row["related_flags"] = related_summaries.get(period_id, [])
    return rows


def _selected_flags(
    flags: list[Flag],
    selected_code: str | None,
    selected_flag_id: str | None,
    selected_codes: Iterable[str] | None,
) -> list[Flag]:
    indexed = [(_flag_id(index, flag), flag) for index, flag in enumerate(flags)]
    if selected_flag_id:
        return [flag for flag_id, flag in indexed if flag_id == selected_flag_id]
    if selected_code:
        return [flag for _, flag in indexed if flag.code == selected_code]
    selected_code_set = set(selected_codes or [])
    if selected_code_set:
        return [flag for _, flag in indexed if flag.code in selected_code_set]
    return [flag for _, flag in indexed]


def _format_datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M %Z")


def _late_clock_minutes(value: datetime) -> int:
    minutes = value.hour * 60 + value.minute
    if value.hour < 6:
        return minutes + 24 * 60
    return minutes


def _bucket_minutes(minutes: int, bucket_size: int) -> int:
    return minutes // bucket_size * bucket_size


def _format_clock_minutes(minutes: int) -> str:
    clock_minutes = minutes % (24 * 60)
    hours, remainder = divmod(clock_minutes, 60)
    return f"{hours:02d}:{remainder:02d}"


def _calculated_tdp_minutes(period: DutyPeriod) -> int:
    if period.period_type != TDP:
        return 0
    breakdown = calculate_tdp_breakdown_between_markets(
        period.origin_city or "",
        period.destination_city or "",
    )
    return int(breakdown.tdp_duration.total_seconds() // 60)


def _period_adp_dates(period: DutyPeriod) -> list[date]:
    start_zone = period.start.tzinfo
    end_zone = period.end.tzinfo
    effective_start = (
        period.effective_start_utc.astimezone(start_zone)
        if start_zone is not None
        else period.effective_start_utc
    )
    effective_end = (
        period.effective_end_utc.astimezone(end_zone)
        if end_zone is not None
        else period.effective_end_utc
    )
    start_date = effective_start.date()
    end_date = effective_end.date()
    if end_date < start_date:
        start_date, end_date = end_date, start_date
    return _date_range(start_date, end_date)


def _consecutive_date_streaks(dates: list[date]) -> list[list[date]]:
    if not dates:
        return []

    streaks: list[list[date]] = []
    current_streak = [dates[0]]
    for current_date in dates[1:]:
        previous_date = current_streak[-1]
        if current_date - previous_date == timedelta(days=1):
            current_streak.append(current_date)
        else:
            streaks.append(current_streak)
            current_streak = [current_date]
    streaks.append(current_streak)
    return streaks


def _date_range(start_date: date, end_date: date) -> list[date]:
    day_count = (end_date - start_date).days + 1
    return [start_date + timedelta(days=offset) for offset in range(day_count)]


def _format_timedelta(duration) -> str:
    total_seconds = round(duration.total_seconds())
    sign = "-" if total_seconds < 0 else ""
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"


def _format_source(period: DutyPeriod) -> str:
    if period.source_file is None:
        return ""
    source = period.source_file.name
    if period.source_row is not None:
        return f"{source}:{period.source_row}"
    return source


def _format_flag_source(flag: Flag) -> str:
    if flag.source_file is None:
        return ""
    source = flag.source_file.name
    if flag.source_row is not None:
        return f"{source}:{flag.source_row}"
    return source


def _format_metadata(metadata: dict[str, Any]) -> str:
    return ", ".join(
        f"{key}={_format_metadata_value(key, value)}"
        for key, value in sorted(metadata.items())
    )


def _flag_id(index: int, flag: Flag) -> str:
    return f"{index}:{flag.code}:{flag.team}:{flag.period_id}"


def _metadata_first(metadata: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        if key in metadata:
            return _format_metadata_value(key, metadata[key])
    return ""


def _affected_flag_summaries(flags: list[Flag]) -> dict[str, list[dict[str, str]]]:
    summaries: dict[str, list[dict[str, str]]] = {}
    for flag in flags:
        summaries.setdefault(flag.period_id, []).append(
            {
                "rule_code": flag.code,
                "role": "affected",
                "message": flag.message,
                "metadata": _format_metadata(flag.metadata),
                "related_periods": ", ".join(flag.related_period_ids),
                "affected_period": flag.period_id,
            }
        )
    return summaries


def _related_flag_summaries(flags: list[Flag]) -> dict[str, list[dict[str, str]]]:
    summaries: dict[str, list[dict[str, str]]] = {}
    for flag in flags:
        for related_period_id in flag.related_period_ids:
            summaries.setdefault(related_period_id, []).append(
                {
                    "rule_code": flag.code,
                    "role": "related",
                    "message": flag.message,
                    "metadata": _format_metadata(flag.metadata),
                    "related_periods": ", ".join(flag.related_period_ids),
                    "affected_period": flag.period_id,
                }
            )
    return summaries


def _format_metadata_value(key: str, value: Any) -> str:
    if key.endswith("_minutes"):
        return format_minutes_as_hhmmss(int(value))
    return str(value)


def format_minutes_as_hhmmss(minutes: int) -> str:
    sign = "-" if minutes < 0 else ""
    total_seconds = abs(minutes) * 60
    hours, remainder = divmod(total_seconds, 3600)
    minutes_part, seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes_part:02d}:{seconds:02d}"
