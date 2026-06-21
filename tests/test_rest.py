from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path

from nba_adp_monitor.config import load_config
from nba_adp_monitor.ingest import load_team_directory
from nba_adp_monitor.models import GDP, TDP, DutyPeriod
from nba_adp_monitor.rest import (
    adp_consecutive_day_rows,
    build_rest_intervals,
    calendar_stress_rows,
    rest_interval_rows,
    summarize_rest,
    team_season_rest_rows,
    team_rest_rows,
)


ROOT = Path(__file__).resolve().parents[1]


def _period(
    team: str,
    period_id: str,
    period_type: str,
    start: datetime,
    end: datetime,
    opponent: str | None = None,
) -> DutyPeriod:
    return DutyPeriod(
        team=team,
        period_id=period_id,
        period_type=period_type,
        start=start,
        end=end,
        start_utc=start,
        end_utc=end,
        effective_start_utc=start,
        effective_end_utc=end,
        adp_minutes=int((end - start).total_seconds() // 60),
        buffer_pre_minutes=0,
        buffer_post_minutes=0,
        opponent=opponent,
        home_away="AWAY" if opponent else None,
        host_city="Boston" if opponent else None,
        origin_city="New York" if period_type == TDP else None,
        destination_city="Boston" if period_type == TDP else None,
    )


class RestAnalyticsTest(unittest.TestCase):
    def test_build_rest_intervals_does_not_mix_teams(self) -> None:
        periods = [
            _period("AAA", "A1", GDP, _dt(1, 8), _dt(1, 10)),
            _period("BBB", "B1", GDP, _dt(1, 9), _dt(1, 11)),
            _period("AAA", "A2", GDP, _dt(1, 20), _dt(1, 22)),
            _period("BBB", "B2", GDP, _dt(2, 1), _dt(2, 3)),
        ]

        intervals = build_rest_intervals(periods)

        self.assertEqual(len(intervals), 2)
        self.assertEqual({interval.team for interval in intervals}, {"AAA", "BBB"})
        self.assertEqual(
            {interval.previous_period_id for interval in intervals},
            {"A1", "B1"},
        )

    def test_rest_severity_classification(self) -> None:
        periods = [
            _period("AAA", "P1", GDP, _dt(1, 0), _dt(1, 1)),
            _period("AAA", "P2", GDP, _dt(1, 0, 30), _dt(1, 1, 30)),
            _period("AAA", "P3", GDP, _dt(1, 7), _dt(1, 8)),
            _period("AAA", "P4", GDP, _dt(1, 18, 30), _dt(1, 19)),
            _period("AAA", "P5", GDP, _dt(2, 10), _dt(2, 11)),
        ]

        intervals = build_rest_intervals(periods)

        self.assertEqual(
            [interval.severity for interval in intervals],
            ["overlap", "under_10h", "under_12h", "normal"],
        )
        self.assertEqual([interval.rest_minutes for interval in intervals], [-30, 330, 630, 900])

    def test_travel_to_game_detection_and_rows(self) -> None:
        periods = [
            _period("AAA", "T1", TDP, _dt(1, 8), _dt(1, 10)),
            _period("AAA", "G1", GDP, _dt(1, 21), _dt(1, 23), opponent="BBB"),
        ]

        intervals = build_rest_intervals(periods)
        rows = rest_interval_rows(intervals)

        self.assertEqual(len(intervals), 1)
        self.assertTrue(intervals[0].is_travel_to_game)
        self.assertEqual(rows[0]["transition_type"], "TDP->GDP")
        self.assertEqual(rows[0]["rest_hhmmss"], "11:00:00")
        self.assertEqual(rows[0]["opponent"], "BBB")

    def test_empty_and_single_period_inputs(self) -> None:
        single_period = [_period("AAA", "P1", GDP, _dt(1, 8), _dt(1, 10))]

        self.assertEqual(build_rest_intervals([]), [])
        self.assertEqual(build_rest_intervals(single_period), [])
        self.assertEqual(summarize_rest([])["median_rest_hhmmss"], "N/A")

    def test_sample_rest_summary_is_consistent(self) -> None:
        config = load_config(ROOT / "config" / "rules.yaml")
        periods = load_team_directory(ROOT / "data" / "teams", config)
        intervals = build_rest_intervals(periods)
        summary = summarize_rest(intervals)

        self.assertEqual(summary["interval_count"], 4143)
        self.assertEqual(summary["team_count"], 30)
        self.assertEqual(summary["travel_to_game_count"], 1713)
        self.assertEqual(summary["travel_to_game_under_12h_count"], 0)
        self.assertEqual(summary["overlap_count"], 199)
        self.assertEqual(summary["under_12h_count"], 101)

    def test_team_and_calendar_stress_rows_are_sorted_for_display(self) -> None:
        config = load_config(ROOT / "config" / "rules.yaml")
        periods = load_team_directory(ROOT / "data" / "teams", config)
        intervals = build_rest_intervals(periods)

        teams = team_rest_rows(intervals)
        windows = calendar_stress_rows(intervals)

        self.assertEqual(len(teams), 30)
        self.assertIn("p10_rest", teams[0])
        team_risk_keys = [
            (
                row["under_12h_count"],
                row["overlap_count"],
                -row["p10_rest_hours"],
            )
            for row in teams
        ]
        self.assertEqual(team_risk_keys, sorted(team_risk_keys, reverse=True))
        self.assertTrue(windows)
        self.assertIn("month", windows[0])

    def test_team_season_rest_rows_total_non_overlap_rest(self) -> None:
        periods = [
            _period("AAA", "P1", GDP, _dt(1, 8), _dt(1, 10)),
            _period("AAA", "P2", GDP, _dt(3, 8), _dt(3, 10)),
            _period("AAA", "P3", GDP, _dt(4, 8), _dt(4, 10)),
        ]
        rows = team_season_rest_rows(build_rest_intervals(periods))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["team"], "AAA")
        self.assertEqual(rows[0]["total_rest"], "68:00:00")
        self.assertEqual(rows[0]["average_rest"], "34:00:00")

    def test_adp_consecutive_day_rows_find_maximum_windows(self) -> None:
        periods = [
            _period("AAA", "P1", GDP, _dt(1, 8), _dt(1, 10)),
            _period("AAA", "P2", GDP, _dt(2, 8), _dt(2, 10)),
            _period("AAA", "P3", GDP, _dt(4, 8), _dt(4, 10)),
            _period("AAA", "P4", GDP, _dt(5, 8), _dt(5, 10)),
            _period("AAA", "P5", GDP, _dt(6, 8), _dt(6, 10)),
        ]
        rows = adp_consecutive_day_rows(periods)

        self.assertEqual(rows[0]["team"], "AAA")
        self.assertEqual(rows[0]["start_date"], "2025-01-04")
        self.assertEqual(rows[0]["end_date"], "2025-01-06")
        self.assertEqual(rows[0]["consecutive_days"], 3)


def _dt(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2025, 1, day, hour, minute, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
