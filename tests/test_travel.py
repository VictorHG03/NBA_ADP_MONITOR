from __future__ import annotations

import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from nba_adp_monitor.config import load_config
from nba_adp_monitor.ingest import load_team_csv
from nba_adp_monitor.travel import (
    NBA_ARENA_COORDINATES,
    _calculate_flight_duration,
    _calculate_great_circle_distance,
    calculate_tdp_breakdown_between_markets,
    calculate_tdp_duration_between_markets,
    calculate_tdp_window_between_markets,
    calculate_total_tdp,
)

ROOT = Path(__file__).resolve().parents[1]


class TravelDutyPeriodTest(unittest.TestCase):
    def test_coordinate_matrix_contains_all_30_nba_teams(self) -> None:
        self.assertEqual(len(NBA_ARENA_COORDINATES), 30)

    def test_same_team_returns_zero_duration(self) -> None:
        self.assertEqual(calculate_total_tdp("BOS", "BOS"), timedelta(0))

    def test_same_market_returns_zero_duration(self) -> None:
        self.assertEqual(calculate_total_tdp("LAL", "LAC"), timedelta(0))

    def test_team_codes_are_normalized(self) -> None:
        self.assertEqual(calculate_total_tdp(" nyk ", "bkn"), timedelta(0))

    def test_unknown_team_code_raises_value_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown NBA team acronym"):
            calculate_total_tdp("BOS", "SEA")

    def test_boston_to_lakers_is_total_tdp_with_logistics_buffers(self) -> None:
        breakdown = calculate_tdp_breakdown_between_markets("BOS", "LAL")

        self.assertGreater(breakdown.distance_miles, 2580.0)
        self.assertLess(breakdown.distance_miles, 2700.0)
        self.assertEqual(
            breakdown.flight_duration,
            timedelta(hours=breakdown.distance_miles / 518.0),
        )
        self.assertEqual(breakdown.penalty_duration, timedelta(hours=0.65))
        self.assertEqual(breakdown.taxi_duration, timedelta(minutes=30))
        self.assertEqual(
            breakdown.tdp_duration,
            breakdown.flight_duration
            + breakdown.penalty_duration
            + breakdown.taxi_duration,
        )
        self.assertEqual(calculate_total_tdp("BOS", "LAL"), breakdown.tdp_duration)

    def test_market_route_supports_pipeline_city_values(self) -> None:
        breakdown = calculate_tdp_breakdown_between_markets("Boston", "Los Angeles")

        self.assertEqual(
            calculate_tdp_duration_between_markets("Boston", "Los Angeles"),
            breakdown.tdp_duration,
        )

    def test_market_route_accepts_team_acronyms(self) -> None:
        breakdown = calculate_tdp_breakdown_between_markets("BOS", "LAC")

        self.assertEqual(
            calculate_tdp_duration_between_markets("BOS", "LAC"),
            breakdown.tdp_duration,
        )
        self.assertEqual(calculate_total_tdp("BOS", "LAC"), breakdown.tdp_duration)

    def test_piecewise_flight_duration_changes_for_short_and_standard_routes(
        self,
    ) -> None:
        short_route = _calculate_flight_duration(200.0)
        standard_route = _calculate_flight_duration(300.0)

        self.assertEqual(short_route, timedelta(hours=(200.0 / 280.0) + 0.5))
        self.assertEqual(standard_route, timedelta(hours=(300.0 / 518.0) + 0.65 + 0.5))

    def test_great_circle_distance_uses_miles(self) -> None:
        distance = _calculate_great_circle_distance(
            NBA_ARENA_COORDINATES["BOS"],
            NBA_ARENA_COORDINATES["LAL"],
        )

        self.assertGreater(distance, 2580.0)
        self.assertLess(distance, 2700.0)

    def test_flight_duration_includes_piecewise_block_time_and_taxi_buffer(
        self,
    ) -> None:
        self.assertEqual(
            _calculate_flight_duration(
                518.0,
            ),
            timedelta(hours=(518.0 / 518.0) + 0.65 + 0.5),
        )

    def test_ingest_ignores_tdp_csv_datetimes_and_uses_config_buffers(self) -> None:
        config = load_config(ROOT / "config" / "rules.yaml")
        with TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "BOS.csv"
            path.write_text(
                (
                    "team,period_id,period_type,start_datetime,end_datetime,"
                    "start_timezone,end_timezone,opponent,home_away,host_city,"
                    "origin_city,destination_city,notes\n"
                    "BOS,BOS_TDP,TDP,,,"
                    "America/New_York,America/Los_Angeles,,,,Boston,Los Angeles,"
                    "synthetic travel\n"
                    "BOS,BOS_GDP,GDP,2025-01-02 12:00,2025-01-02 14:00,"
                    "America/Los_Angeles,America/Los_Angeles,LAL,AWAY,"
                    "Los Angeles,,,synthetic game\n"
                ),
                encoding="utf-8",
            )

            periods = load_team_csv(path, config)

        period = periods[0]
        next_game = periods[1]
        expected_start_utc, expected_end_utc = calculate_tdp_window_between_markets(
            "Boston",
            "Los Angeles",
            previous_event_end_utc=None,
            next_event_start_utc=next_game.start_utc,
            target_arrival_before_event_minutes=(
                config.travel.target_arrival_before_event_minutes
            ),
        )
        calculated_minutes = int(
            (expected_end_utc - expected_start_utc).total_seconds() // 60
        )
        expected_pre_minutes = config.default_buffers["TDP"].pre_minutes
        expected_post_minutes = config.default_buffers["TDP"].post_minutes

        self.assertEqual(period.buffer_pre_minutes, expected_pre_minutes)
        self.assertEqual(period.buffer_post_minutes, expected_post_minutes)
        self.assertEqual(period.start_timezone, "America/New_York")
        self.assertEqual(period.end_timezone, "America/Los_Angeles")
        self.assertEqual(next_game.start_timezone, "America/Los_Angeles")
        self.assertEqual(next_game.end_timezone, "America/Los_Angeles")
        self.assertEqual(period.start_utc, expected_start_utc)
        self.assertEqual(period.end_utc, expected_end_utc)
        self.assertEqual(
            int((period.end_utc - period.start_utc).total_seconds() // 60),
            calculated_minutes,
        )
        self.assertEqual(
            period.adp_minutes,
            calculated_minutes + expected_pre_minutes + expected_post_minutes,
        )


if __name__ == "__main__":
    unittest.main()
