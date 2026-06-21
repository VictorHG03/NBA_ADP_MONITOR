from __future__ import annotations

import unittest

import pandas as pd

from nba_adp_monitor.charts import (
    gdp_finish_time_heatmap,
    home_away_games_chart,
    max_consecutive_adp_chart,
    max_consecutive_free_days_chart,
    monthly_rest_heatmap,
    rest_distribution_chart,
    team_rest_risk_chart,
    team_average_rest_chart,
    team_average_tdp_chart,
    team_free_days_chart,
    team_tdp_count_chart,
    travel_to_game_chart,
)


class RestChartsTest(unittest.TestCase):
    def test_rest_charts_are_serializable(self) -> None:
        df = pd.DataFrame(
            [
                {
                    "team": "BOS",
                    "current_date": "2025-01-02",
                    "current_month": "2025-01",
                    "current_period_id": "BOS_002",
                    "transition_type": "TDP->GDP",
                    "rest_hours": 11.5,
                    "severity": "under_12h",
                    "is_under_12h": True,
                    "is_overlap": False,
                },
                {
                    "team": "LAL",
                    "current_date": "2025-01-03",
                    "current_month": "2025-01",
                    "current_period_id": "LAL_002",
                    "transition_type": "GDP->GDP",
                    "rest_hours": 18,
                    "severity": "normal",
                    "is_under_12h": False,
                    "is_overlap": False,
                },
            ]
        )

        charts = [
            rest_distribution_chart(df),
            team_rest_risk_chart(df),
            travel_to_game_chart(df),
            monthly_rest_heatmap(df),
            team_average_rest_chart(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "average_rest_hours": 24.5,
                            "average_rest": "24:30:00",
                            "total_rest_hours": 2400.0,
                            "total_rest": "2400:00:00",
                            "interval_count": 98,
                            "overlap_count": 0,
                        }
                    ]
                )
            ),
            team_average_tdp_chart(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "average_tdp_hours": 2.5,
                            "average_tdp": "02:30:00",
                            "total_tdp_hours": 100.0,
                            "total_tdp": "100:00:00",
                            "tdp_count": 40,
                        }
                    ]
                )
            ),
            team_tdp_count_chart(pd.DataFrame([{"team": "BOS", "tdp_count": 40}])),
            team_free_days_chart(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "free_day_count": 80,
                            "free_day_share": 35.0,
                            "adp_day_count": 148,
                            "season_days": 228,
                            "season_start": "2024-10-22",
                            "season_end": "2025-04-13",
                        }
                    ]
                )
            ),
            gdp_finish_time_heatmap(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "finish_time_bucket": "21:30",
                            "finish_bucket_minutes": 1290,
                            "finish_count": 8,
                            "finish_share": 9.8,
                            "gdp_count": 82,
                            "average_finish_time": "21:58",
                            "average_finish_minutes": 1318,
                            "latest_finish_time": "23:10",
                        }
                    ]
                )
            ),
            max_consecutive_free_days_chart(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "free_start_date": "2025-01-06",
                            "free_end_date": "2025-01-10",
                            "consecutive_free_days": 5,
                            "free_day_count": 80,
                            "season_days": 170,
                        }
                    ]
                )
            ),
            max_consecutive_adp_chart(
                pd.DataFrame(
                    [
                        {
                            "team": "BOS",
                            "start_date": "2025-01-01",
                            "end_date": "2025-01-05",
                            "consecutive_days": 5,
                        }
                    ]
                )
            ),
            home_away_games_chart(
                pd.DataFrame(
                    [
                        {"team": "BOS", "home_away": "HOME", "game_count": 41},
                        {"team": "BOS", "home_away": "AWAY", "game_count": 41},
                    ]
                )
            ),
        ]

        for chart in charts:
            self.assertIsInstance(chart.to_dict(), dict)

    def test_rest_charts_handle_empty_frames(self) -> None:
        empty = pd.DataFrame()

        charts = [
            rest_distribution_chart(empty),
            team_rest_risk_chart(empty),
            travel_to_game_chart(empty),
            monthly_rest_heatmap(empty),
            team_average_rest_chart(empty),
            team_average_tdp_chart(empty),
            team_tdp_count_chart(empty),
            team_free_days_chart(empty),
            gdp_finish_time_heatmap(empty),
            max_consecutive_adp_chart(empty),
            max_consecutive_free_days_chart(empty),
            home_away_games_chart(empty),
        ]

        for chart in charts:
            self.assertIsInstance(chart.to_dict(), dict)


if __name__ == "__main__":
    unittest.main()
