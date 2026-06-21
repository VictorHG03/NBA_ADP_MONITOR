from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any

from .models import GDP, TDP, DutyPeriod


UNDER_10H_MINUTES = 600
UNDER_12H_MINUTES = 720
SEVERITY_ORDER = ("overlap", "under_10h", "under_12h", "normal")


@dataclass(frozen=True)
class RestInterval:
    team: str
    previous_period_id: str
    current_period_id: str
    previous_period_type: str
    current_period_type: str
    rest_minutes: int
    transition_type: str
    severity: str
    current_date: str
    current_month: str
    opponent: str
    home_away: str
    host_city: str
    origin_city: str
    destination_city: str

    @property
    def rest_hours(self) -> float:
        return round(self.rest_minutes / 60, 2)

    @property
    def is_travel_to_game(self) -> bool:
        return self.previous_period_type == TDP and self.current_period_type == GDP

    @property
    def is_overlap(self) -> bool:
        return self.rest_minutes < 0

    @property
    def is_under_10h(self) -> bool:
        return 0 <= self.rest_minutes < UNDER_10H_MINUTES

    @property
    def is_under_12h(self) -> bool:
        return 0 <= self.rest_minutes < UNDER_12H_MINUTES


def build_rest_intervals(periods: list[DutyPeriod]) -> list[RestInterval]:
    by_team: dict[str, list[DutyPeriod]] = defaultdict(list)
    for period in periods:
        by_team[period.team].append(period)

    intervals: list[RestInterval] = []
    for team, team_periods in by_team.items():
        ordered = sorted(team_periods, key=lambda period: period.effective_start_utc)
        for previous, current in zip(ordered, ordered[1:]):
            rest_minutes = int(
                (
                    current.effective_start_utc - previous.effective_end_utc
                ).total_seconds()
                // 60
            )
            intervals.append(
                RestInterval(
                    team=team,
                    previous_period_id=previous.period_id,
                    current_period_id=current.period_id,
                    previous_period_type=previous.period_type,
                    current_period_type=current.period_type,
                    rest_minutes=rest_minutes,
                    transition_type=f"{previous.period_type}->{current.period_type}",
                    severity=_rest_severity(rest_minutes),
                    current_date=current.start.date().isoformat(),
                    current_month=current.start.strftime("%Y-%m"),
                    opponent=current.opponent or "",
                    home_away=current.home_away or "",
                    host_city=current.host_city or "",
                    origin_city=current.origin_city or "",
                    destination_city=current.destination_city or "",
                )
            )

    return sorted(intervals, key=lambda item: (item.team, item.current_date, item.current_period_id))


def summarize_rest(intervals: list[RestInterval]) -> dict[str, Any]:
    if not intervals:
        return {
            "interval_count": 0,
            "team_count": 0,
            "median_rest_minutes": None,
            "median_rest_hhmmss": "N/A",
            "min_rest_minutes": None,
            "min_rest_hhmmss": "N/A",
            "min_non_overlap_minutes": None,
            "min_non_overlap_hhmmss": "N/A",
            "overlap_count": 0,
            "under_10h_count": 0,
            "under_12h_count": 0,
            "travel_to_game_count": 0,
            "travel_to_game_under_12h_count": 0,
            "worst_team": "",
            "worst_team_under_12h_count": 0,
        }

    rest_values = [interval.rest_minutes for interval in intervals]
    non_overlap_values = [
        interval.rest_minutes for interval in intervals if interval.rest_minutes >= 0
    ]
    under_12h_by_team: dict[str, int] = defaultdict(int)
    for interval in intervals:
        if interval.is_under_12h:
            under_12h_by_team[interval.team] += 1

    worst_team, worst_count = _max_count(under_12h_by_team)

    median_minutes = round(median(rest_values))
    min_rest_minutes = min(rest_values)
    min_non_overlap_minutes = min(non_overlap_values) if non_overlap_values else None

    return {
        "interval_count": len(intervals),
        "team_count": len({interval.team for interval in intervals}),
        "median_rest_minutes": median_minutes,
        "median_rest_hhmmss": _format_minutes_as_hhmmss(median_minutes),
        "min_rest_minutes": min_rest_minutes,
        "min_rest_hhmmss": _format_minutes_as_hhmmss(min_rest_minutes),
        "min_non_overlap_minutes": min_non_overlap_minutes,
        "min_non_overlap_hhmmss": (
            _format_minutes_as_hhmmss(min_non_overlap_minutes)
            if min_non_overlap_minutes is not None
            else "N/A"
        ),
        "overlap_count": sum(interval.is_overlap for interval in intervals),
        "under_10h_count": sum(interval.is_under_10h for interval in intervals),
        "under_12h_count": sum(interval.is_under_12h for interval in intervals),
        "travel_to_game_count": sum(interval.is_travel_to_game for interval in intervals),
        "travel_to_game_under_12h_count": sum(
            interval.is_travel_to_game and interval.is_under_12h
            for interval in intervals
        ),
        "worst_team": worst_team,
        "worst_team_under_12h_count": worst_count,
    }


def rest_interval_rows(intervals: list[RestInterval]) -> list[dict[str, Any]]:
    return [
        {
            "team": interval.team,
            "previous_period_id": interval.previous_period_id,
            "current_period_id": interval.current_period_id,
            "previous_period_type": interval.previous_period_type,
            "current_period_type": interval.current_period_type,
            "transition_type": interval.transition_type,
            "rest_minutes": interval.rest_minutes,
            "rest_hours": interval.rest_hours,
            "rest_hhmmss": _format_minutes_as_hhmmss(interval.rest_minutes),
            "severity": interval.severity,
            "current_date": interval.current_date,
            "current_month": interval.current_month,
            "opponent": interval.opponent,
            "home_away": interval.home_away,
            "host_city": interval.host_city,
            "origin_city": interval.origin_city,
            "destination_city": interval.destination_city,
            "is_travel_to_game": interval.is_travel_to_game,
            "is_overlap": interval.is_overlap,
            "is_under_10h": interval.is_under_10h,
            "is_under_12h": interval.is_under_12h,
        }
        for interval in intervals
    ]


def team_rest_rows(intervals: list[RestInterval]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    by_team: dict[str, list[RestInterval]] = defaultdict(list)
    for interval in intervals:
        by_team[interval.team].append(interval)

    for team, team_intervals in sorted(by_team.items()):
        rest_values = [interval.rest_minutes for interval in team_intervals]
        median_minutes = round(median(rest_values))
        p10_minutes = _percentile(rest_values, 10)
        rows.append(
            {
                "team": team,
                "interval_count": len(team_intervals),
                "median_rest_hours": round(median_minutes / 60, 1),
                "median_rest": _format_minutes_as_hhmmss(median_minutes),
                "p10_rest_hours": round(p10_minutes / 60, 1),
                "p10_rest": _format_minutes_as_hhmmss(p10_minutes),
                "under_10h_count": sum(interval.is_under_10h for interval in team_intervals),
                "under_12h_count": sum(interval.is_under_12h for interval in team_intervals),
                "overlap_count": sum(interval.is_overlap for interval in team_intervals),
                "travel_to_game_under_12h_count": sum(
                    interval.is_travel_to_game and interval.is_under_12h
                    for interval in team_intervals
                ),
            }
        )

    return sorted(
        rows,
        key=lambda row: (
            row["under_12h_count"],
            row["overlap_count"],
            -row["p10_rest_hours"],
        ),
        reverse=True,
    )


def team_season_rest_rows(intervals: list[RestInterval]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    by_team: dict[str, list[RestInterval]] = defaultdict(list)
    for interval in intervals:
        by_team[interval.team].append(interval)

    for team, team_intervals in sorted(by_team.items()):
        non_overlap_rest = [
            max(0, interval.rest_minutes) for interval in team_intervals
        ]
        total_minutes = sum(non_overlap_rest)
        average_minutes = round(total_minutes / len(team_intervals))
        rows.append(
            {
                "team": team,
                "interval_count": len(team_intervals),
                "total_rest_minutes": total_minutes,
                "total_rest_hours": round(total_minutes / 60, 1),
                "total_rest": _format_minutes_as_hhmmss(total_minutes),
                "average_rest_minutes": average_minutes,
                "average_rest_hours": round(average_minutes / 60, 1),
                "average_rest": _format_minutes_as_hhmmss(average_minutes),
                "overlap_count": sum(interval.is_overlap for interval in team_intervals),
            }
        )

    return sorted(rows, key=lambda row: row["average_rest_hours"], reverse=True)


def adp_consecutive_day_rows(periods: list[DutyPeriod]) -> list[dict[str, Any]]:
    duty_dates_by_team: dict[str, set[date]] = defaultdict(set)
    for period in periods:
        duty_dates_by_team[period.team].update(_adp_dates(period))

    rows: list[dict[str, Any]] = []
    for team, duty_dates in sorted(duty_dates_by_team.items()):
        streaks = _consecutive_date_streaks(sorted(duty_dates))
        if not streaks:
            continue

        max_days = max(len(streak) for streak in streaks)
        for streak in streaks:
            if len(streak) != max_days:
                continue
            rows.append(
                {
                    "team": team,
                    "start_date": streak[0].isoformat(),
                    "end_date": streak[-1].isoformat(),
                    "consecutive_days": len(streak),
                }
            )

    return sorted(
        rows,
        key=lambda row: (-row["consecutive_days"], row["team"], row["start_date"]),
    )


def calendar_stress_rows(intervals: list[RestInterval]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    by_window: dict[tuple[str, str], list[RestInterval]] = defaultdict(list)
    for interval in intervals:
        by_window[(interval.team, interval.current_month)].append(interval)

    for (team, month), month_intervals in sorted(by_window.items()):
        rest_values = [interval.rest_minutes for interval in month_intervals]
        p10_minutes = _percentile(rest_values, 10)
        rows.append(
            {
                "team": team,
                "month": month,
                "interval_count": len(month_intervals),
                "p10_rest_hours": round(p10_minutes / 60, 1),
                "p10_rest": _format_minutes_as_hhmmss(p10_minutes),
                "under_10h_count": sum(interval.is_under_10h for interval in month_intervals),
                "under_12h_count": sum(interval.is_under_12h for interval in month_intervals),
                "overlap_count": sum(interval.is_overlap for interval in month_intervals),
            }
        )

    return sorted(
        rows,
        key=lambda row: (
            row["under_12h_count"],
            row["overlap_count"],
            -row["p10_rest_hours"],
        ),
        reverse=True,
    )


def _adp_dates(period: DutyPeriod) -> set[date]:
    start_date = period.effective_start_utc.date()
    end_date = period.effective_end_utc.date()
    return set(_date_range(start_date, end_date))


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


def _rest_severity(rest_minutes: int) -> str:
    if rest_minutes < 0:
        return "overlap"
    if rest_minutes < UNDER_10H_MINUTES:
        return "under_10h"
    if rest_minutes < UNDER_12H_MINUTES:
        return "under_12h"
    return "normal"


def _format_minutes_as_hhmmss(minutes: int) -> str:
    sign = "-" if minutes < 0 else ""
    total_seconds = abs(minutes) * 60
    hours, remainder = divmod(total_seconds, 3600)
    minutes_part, seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes_part:02d}:{seconds:02d}"


def _percentile(values: list[int], percentile: int) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = round((len(ordered) - 1) * percentile / 100)
    return ordered[index]


def _max_count(counts: dict[str, int]) -> tuple[str, int]:
    if not counts:
        return "", 0
    team, count = max(counts.items(), key=lambda item: (item[1], item[0]))
    return team, count
