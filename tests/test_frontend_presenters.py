from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path

from nba_adp_monitor.config import load_config
from nba_adp_monitor.frontend import (
    buffer_rows,
    flag_rows,
    format_minutes_as_hhmmss,
    gdp_finish_time_distribution_rows,
    gdp_finish_time_rows,
    home_away_game_rows,
    period_rows,
    period_rows_for_evaluation,
    rule_rows,
    summarize_evaluation,
    summarize_periods,
    team_free_day_rows,
    team_free_day_streak_rows,
    team_mileage_rows,
    team_tdp_summary_rows,
    travel_rows,
)
from nba_adp_monitor.ingest import load_team_directory
from nba_adp_monitor.models import GDP, DutyPeriod, Flag
from nba_adp_monitor.rules import evaluate_rules
from nba_adp_monitor.travel import (
    calculate_adp_duration,
    calculate_tdp_breakdown_between_markets,
)
from nba_adp_monitor.validators import validate_calendar

ROOT = Path(__file__).resolve().parents[1]


def _format_timedelta(duration):
    total_seconds = round(duration.total_seconds())
    sign = "-" if total_seconds < 0 else ""
    total_seconds = abs(total_seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"


class FrontendPresentersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(ROOT / "config" / "rules.yaml")
        self.periods = load_team_directory(ROOT / "data" / "teams", self.config)
        self.flags = validate_calendar(self.periods)
        self.flags.extend(evaluate_rules(self.periods, self.config))

    def test_period_summary_counts_loaded_csvs(self) -> None:
        summary = summarize_periods(self.periods)

        self.assertEqual(summary["period_count"], 4173)
        self.assertEqual(summary["team_count"], 30)
        self.assertEqual(summary["gdp_count"], 2460)
        self.assertEqual(summary["tdp_count"], 1713)
        self.assertGreater(summary["average_adp_minutes"], 0)
        self.assertEqual(summary["average_adp_hhmmss"], "05:46:00")

    def test_period_summary_can_be_scoped_to_one_team(self) -> None:
        lal_periods = [period for period in self.periods if period.team == "LAL"]
        summary = summarize_periods(lal_periods)

        self.assertGreater(summary["period_count"], 82)
        self.assertEqual(summary["team_count"], 1)
        self.assertEqual(summary["gdp_count"], 82)
        self.assertGreater(summary["tdp_count"], 0)

    def test_period_rows_include_source_and_buffers(self) -> None:
        rows = period_rows(self.periods)

        self.assertEqual(len(rows), 4173)
        self.assertIn("source", rows[0])
        self.assertIn("pre_buffer", rows[0])
        self.assertIn("post_buffer", rows[0])
        self.assertIn("adp", rows[0])
        self.assertRegex(rows[0]["adp"], r"\d{2}:\d{2}:\d{2}")

    def test_travel_rows_use_calculated_tdp_durations(self) -> None:
        rows = travel_rows(self.periods)
        first_row = rows[0]

        self.assertEqual(len(rows), 1713)
        breakdown = calculate_tdp_breakdown_between_markets(
            first_row["origin_city"],
            first_row["destination_city"],
        )
        expected_adp = calculate_adp_duration(
            breakdown.tdp_duration,
            pre_minutes=first_row["pre_buffer"],
            post_minutes=first_row["post_buffer"],
        )

        self.assertEqual(
            first_row["distance_miles"], round(breakdown.distance_miles, 1)
        )
        self.assertEqual(
            first_row["flight_minutes"],
            int(breakdown.flight_duration.total_seconds() // 60),
        )
        self.assertEqual(
            first_row["penalty_minutes"],
            int(breakdown.penalty_duration.total_seconds() // 60),
        )
        self.assertEqual(
            first_row["taxi_minutes"],
            int(breakdown.taxi_duration.total_seconds() // 60),
        )
        self.assertEqual(
            first_row["tdp_minutes"],
            int(breakdown.tdp_duration.total_seconds() // 60),
        )
        self.assertEqual(
            first_row["flight"], _format_timedelta(breakdown.flight_duration)
        )
        self.assertEqual(
            first_row["penalty"], _format_timedelta(breakdown.penalty_duration)
        )
        self.assertEqual(first_row["taxi"], _format_timedelta(breakdown.taxi_duration))
        self.assertEqual(first_row["tdp"], _format_timedelta(breakdown.tdp_duration))
        self.assertEqual(first_row["adp"], _format_timedelta(expected_adp))
        self.assertEqual(
            first_row["adp_minutes"],
            int(expected_adp.total_seconds() // 60),
        )

    def test_team_tdp_summary_rows_are_ready_for_charts(self) -> None:
        rows = team_tdp_summary_rows(self.periods)

        self.assertEqual(len(rows), 30)
        self.assertEqual(sum(row["tdp_count"] for row in rows), 1713)
        self.assertTrue(all("average_tdp" in row for row in rows))
        self.assertTrue(all(row["total_tdp_minutes"] >= 0 for row in rows))

    def test_team_free_day_rows_count_days_inside_team_season(self) -> None:
        rows = team_free_day_rows(self.periods)

        self.assertEqual(len(rows), 30)
        self.assertTrue(all(row["season_days"] > 0 for row in rows))
        self.assertTrue(all(row["free_day_count"] >= 0 for row in rows))
        self.assertTrue(all(row["adp_day_count"] > 0 for row in rows))
        self.assertTrue(all("free_day_share" in row for row in rows))

    def test_team_mileage_rows_are_sorted_by_total_distance(self) -> None:
        rows = team_mileage_rows(self.periods)

        self.assertEqual(len(rows), 30)
        self.assertTrue(all(row["route_count"] == 29 for row in rows))
        self.assertTrue(all(row["avg_miles"] == row["total_miles"] / 29 for row in rows))
        self.assertGreaterEqual(
            rows[0]["total_miles"],
            rows[-1]["total_miles"],
        )

    def test_team_free_day_rows_use_effective_adp_dates(self) -> None:
        periods = [
            _period(
                "AAA",
                "AAA_001",
                _dt(2, 1),
                _dt(2, 2),
                effective_start=_dt(1, 23),
                effective_end=_dt(2, 3),
            ),
            _period("AAA", "AAA_002", _dt(5, 10), _dt(5, 11)),
        ]

        rows = team_free_day_rows(periods)
        streaks = team_free_day_streak_rows(periods)

        self.assertEqual(rows[0]["season_start"], "2025-01-01")
        self.assertEqual(rows[0]["season_end"], "2025-01-05")
        self.assertEqual(rows[0]["season_days"], 5)
        self.assertEqual(rows[0]["adp_day_count"], 3)
        self.assertEqual(rows[0]["free_day_count"], 2)
        self.assertEqual(rows[0]["free_day_share"], 40.0)
        self.assertEqual(streaks[0]["free_start_date"], "2025-01-03")
        self.assertEqual(streaks[0]["free_end_date"], "2025-01-04")
        self.assertEqual(streaks[0]["consecutive_free_days"], 2)

    def test_gdp_finish_time_rows_pick_team_modes(self) -> None:
        rows = gdp_finish_time_rows(self.periods)

        self.assertEqual(len(rows), 30)
        self.assertTrue(all(row["gdp_count"] == 82 for row in rows))
        self.assertRegex(rows[0]["finish_time"], r"\d{2}:\d{2}")
        self.assertTrue(all(row["finish_minutes"] > 0 for row in rows))
        self.assertTrue(all(row["finish_count"] > 0 for row in rows))

    def test_gdp_finish_time_distribution_rows_bucket_team_finishes(self) -> None:
        rows = gdp_finish_time_distribution_rows(self.periods)

        self.assertTrue(rows)
        self.assertEqual(
            {row["team"] for row in rows},
            {period.team for period in self.periods},
        )
        self.assertTrue(all(row["finish_count"] > 0 for row in rows))
        self.assertTrue(all(row["finish_bucket_minutes"] % 30 == 0 for row in rows))
        self.assertTrue(all(row["average_finish_time"] for row in rows))

    def test_home_away_game_rows_include_two_bars_per_team(self) -> None:
        rows = home_away_game_rows(self.periods)

        self.assertEqual(len(rows), 60)
        self.assertEqual(sum(row["game_count"] for row in rows), 2460)
        self.assertEqual({row["home_away"] for row in rows}, {"HOME", "AWAY"})

    def test_rule_and_buffer_rows_are_ready_for_display(self) -> None:
        rules = rule_rows(self.config)
        buffers = buffer_rows(self.config)

        self.assertTrue(any(row["rule"] == "max_single_adp" for row in rules))
        self.assertEqual(len(buffers), 2)
        self.assertTrue(all(row["scope"] == "default" for row in buffers))

    def test_evaluation_summary_counts_sample_flags(self) -> None:
        summary = summarize_evaluation(self.flags, self.periods)

        self.assertEqual(summary["flag_count"], 2396)
        self.assertEqual(summary["rule_count"], 4)
        self.assertEqual(summary["affected_period_count"], 1920)
        self.assertEqual(summary["related_period_count"], 1609)
        self.assertEqual(summary["flags_by_code"]["DUTY_PERIOD_OVERLAP"], 199)
        self.assertEqual(summary["flags_by_code"]["MIN_REST_VIOLATION"], 101)
        self.assertEqual(summary["flags_by_code"]["LATE_NIGHT_DUTY_END"], 1541)

    def test_flag_rows_include_affected_related_and_metadata(self) -> None:
        rows = flag_rows(self.flags)
        rest_row = next(
            row
            for row in rows
            if row["rule_code"] in {"DUTY_PERIOD_OVERLAP", "MIN_REST_VIOLATION"}
        )

        self.assertTrue(rest_row["affected_period_type"])
        self.assertTrue(rest_row["affected_period"])
        self.assertTrue(rest_row["related_periods"])
        self.assertRegex(rest_row["observed"], r"-?\d{2}:\d{2}:\d{2}")
        self.assertEqual(rest_row["limit"], "10:00:00")
        self.assertIn("observed_minutes", rest_row["metadata_detail"])
        self.assertIn("limit_minutes", rest_row["metadata_detail"])

    def test_flag_rows_render_timezone_metadata(self) -> None:
        rows = flag_rows(
            [
                Flag(
                    code="TIMEZONE_ADP_CAP_EXCEEDED",
                    team="AAA",
                    period_id="AAA_TDP_001",
                    period_type="TDP",
                    message="Timezone ADP cap exceeded.",
                    metadata={
                        "observed_minutes": 601,
                        "limit_minutes": 600,
                        "timezone_delta_hours": 2,
                        "start_timezone": "America/Chicago",
                        "end_timezone": "America/Los_Angeles",
                    },
                )
            ]
        )
        row = rows[0]

        self.assertEqual(row["observed"], "10:01:00")
        self.assertEqual(row["limit"], "10:00:00")
        self.assertIn("timezone_delta_hours=2", row["metadata_detail"])
        self.assertIn("start_timezone=America/Chicago", row["metadata_detail"])
        self.assertIn("end_timezone=America/Los_Angeles", row["metadata_detail"])

    def test_flag_rows_render_late_night_end_metadata(self) -> None:
        rows = flag_rows(
            [
                Flag(
                    code="LATE_NIGHT_DUTY_END",
                    team="AAA",
                    period_id="AAA_GDP_001",
                    period_type="GDP",
                    message="Late-night duty end.",
                    metadata={
                        "observed_end_minutes": 90,
                        "window_start_minutes": 60,
                        "window_end_minutes": 360,
                        "end_timezone": "America/New_York",
                    },
                )
            ]
        )
        row = rows[0]

        self.assertEqual(row["observed"], "01:30:00")
        self.assertIn("observed_end_minutes=01:30:00", row["metadata_detail"])
        self.assertIn("window_start_minutes=01:00:00", row["metadata_detail"])
        self.assertIn("window_end_minutes=06:00:00", row["metadata_detail"])
        self.assertIn("end_timezone=America/New_York", row["metadata_detail"])

    def test_period_rows_for_evaluation_include_global_flag_context(self) -> None:
        rows = period_rows_for_evaluation(self.periods, self.flags)
        by_period_id = {row["period_id"]: row for row in rows}
        first_flag = flag_rows(self.flags)[0]
        affected_period = first_flag["affected_period"]
        related_period = first_flag["related_periods"].split(", ")[0]

        self.assertEqual(by_period_id[affected_period]["evaluation_status"], "affected")
        self.assertTrue(by_period_id[affected_period]["affected_flags"])
        self.assertTrue(by_period_id[related_period]["related_flags"])
        self.assertTrue(any(row["evaluation_status"] == "clear" for row in rows))

    def test_period_rows_for_evaluation_marks_affected_and_related(self) -> None:
        related_flag = next(
            row for row in flag_rows(self.flags) if row["related_periods"]
        )
        rows = period_rows_for_evaluation(
            self.periods,
            self.flags,
            selected_code=related_flag["rule_code"],
        )
        statuses = {row["period_id"]: row["evaluation_status"] for row in rows}

        self.assertEqual(statuses[related_flag["affected_period"]], "affected")
        self.assertEqual(
            statuses[related_flag["related_periods"].split(", ")[0]],
            "related",
        )
        self.assertTrue(any(status == "clear" for status in statuses.values()))

    def test_period_rows_for_evaluation_filters_multiple_rule_codes(self) -> None:
        periods = [
            _period("AAA", "AAA_001", _dt(1, 10), _dt(1, 11)),
            _period("AAA", "AAA_002", _dt(1, 12), _dt(1, 13)),
        ]
        flags = [
            Flag(
                code="RULE_A",
                team="AAA",
                period_id="AAA_001",
                period_type="GDP",
                message="Rule A.",
                related_period_ids=["AAA_002"],
            ),
            Flag(
                code="RULE_B",
                team="AAA",
                period_id="AAA_002",
                period_type="GDP",
                message="Rule B.",
            ),
        ]

        rows = period_rows_for_evaluation(
            periods,
            flags,
            selected_codes=["RULE_A"],
        )
        by_period_id = {row["period_id"]: row for row in rows}

        self.assertEqual(by_period_id["AAA_001"]["evaluation_status"], "affected")
        self.assertEqual(by_period_id["AAA_002"]["evaluation_status"], "related")
        self.assertEqual(
            [flag["rule_code"] for flag in by_period_id["AAA_001"]["affected_flags"]],
            ["RULE_A"],
        )
        self.assertEqual(
            [flag["rule_code"] for flag in by_period_id["AAA_002"]["related_flags"]],
            ["RULE_A"],
        )
        self.assertEqual(by_period_id["AAA_002"]["affected_flags"], [])

    def test_period_rows_for_evaluation_handles_no_flags(self) -> None:
        summary = summarize_evaluation([], self.periods)
        rows = period_rows_for_evaluation(self.periods, [])

        self.assertEqual(summary["flag_count"], 0)
        self.assertEqual(summary["affected_period_count"], 0)
        self.assertTrue(all(row["evaluation_status"] == "clear" for row in rows))

    def test_minutes_format_supports_positive_zero_and_negative_values(self) -> None:
        self.assertEqual(format_minutes_as_hhmmss(0), "00:00:00")
        self.assertEqual(format_minutes_as_hhmmss(75), "01:15:00")
        self.assertEqual(format_minutes_as_hhmmss(-30), "-00:30:00")


def _period(
    team: str,
    period_id: str,
    start: datetime,
    end: datetime,
    *,
    effective_start: datetime | None = None,
    effective_end: datetime | None = None,
) -> DutyPeriod:
    effective_start = effective_start or start
    effective_end = effective_end or end
    return DutyPeriod(
        team=team,
        period_id=period_id,
        period_type=GDP,
        start=start,
        end=end,
        start_utc=start,
        end_utc=end,
        effective_start_utc=effective_start,
        effective_end_utc=effective_end,
        adp_minutes=int((effective_end - effective_start).total_seconds() // 60),
        buffer_pre_minutes=int((start - effective_start).total_seconds() // 60),
        buffer_post_minutes=int((effective_end - end).total_seconds() // 60),
        opponent="BBB",
        home_away="HOME",
        host_city="Test City",
    )


def _dt(day: int, hour: int) -> datetime:
    return datetime(2025, 1, day, hour, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
