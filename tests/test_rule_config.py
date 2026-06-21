from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from pathlib import Path
from zoneinfo import ZoneInfo

from nba_adp_monitor.config import ConfigError, RuleConfig, load_config
from nba_adp_monitor.ingest import load_team_directory
from nba_adp_monitor.models import GDP, TDP, DutyPeriod
from nba_adp_monitor.rules import evaluate_rules, validate_rule_configs


ROOT = Path(__file__).resolve().parents[1]


class RuleConfigTest(unittest.TestCase):
    def test_unknown_rule_is_rejected_by_rule_registry(self) -> None:
        with self.assertRaisesRegex(ConfigError, "Unknown rule"):
            validate_rule_configs({"unknown_rule": RuleConfig(enabled=True, params={})})

    def test_missing_rule_parameter_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "missing required parameters"):
            validate_rule_configs({"max_single_adp": RuleConfig(enabled=True, params={})})

    def test_extra_rule_parameter_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "unknown parameters"):
            validate_rule_configs(
                {
                    "max_single_adp": RuleConfig(
                        enabled=True,
                        params={"limit_minutes": 840, "unexpected": 1},
                    )
                }
            )

    def test_disabled_rule_is_not_evaluated(self) -> None:
        config = load_config(ROOT / "config" / "rules.yaml")
        rules = dict(config.rules)
        rules["min_rest_between_periods"] = RuleConfig(
            enabled=False,
            params={"minimum_minutes": 600},
        )
        disabled_config = replace(config, rules=rules)
        periods = load_team_directory(ROOT / "data" / "teams", disabled_config)

        flags = evaluate_rules(periods, disabled_config)
        codes = {flag.code for flag in flags}

        self.assertNotIn("DUTY_PERIOD_OVERLAP", codes)
        self.assertNotIn("MIN_REST_VIOLATION", codes)
        self.assertIn("MAX_CONSECUTIVE_DUTY_DAYS_EXCEEDED", codes)

    def test_weekly_adp_cap_uses_168_hour_window(self) -> None:
        config = replace(
            load_config(ROOT / "config" / "rules.yaml"),
            rules={
                "weekly_adp_cap": RuleConfig(
                    enabled=True,
                    params={"window_hours": 168, "limit_minutes": 3600},
                )
            },
        )
        periods = [
            _period("AAA_001", _dt(1), 1500),
            _period("AAA_002", _dt(3), 1500),
            _period("AAA_003", _dt(5), 1500),
        ]

        flags = evaluate_rules(periods, config)

        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].code, "WEEKLY_ADP_CAP_EXCEEDED")
        self.assertEqual(flags[0].metadata["window_hours"], 168)
        self.assertEqual(flags[0].metadata["limit_minutes"], 3600)

    def test_monthly_adp_cap_uses_672_hour_window(self) -> None:
        config = replace(
            load_config(ROOT / "config" / "rules.yaml"),
            rules={
                "monthly_adp_cap": RuleConfig(
                    enabled=True,
                    params={"window_hours": 672, "limit_minutes": 11400},
                )
            },
        )
        periods = [
            _period("AAA_001", _dt(1), 4000),
            _period("AAA_002", _dt(10), 4000),
            _period("AAA_003", _dt(20), 4000),
        ]

        flags = evaluate_rules(periods, config)

        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].code, "MONTHLY_ADP_CAP_EXCEEDED")
        self.assertEqual(flags[0].metadata["window_hours"], 672)
        self.assertEqual(flags[0].metadata["limit_minutes"], 11400)

    def test_timezone_violation_ignores_one_hour_tdp_crossing(self) -> None:
        flags = evaluate_rules(
            [
                _timezone_period(
                    "AAA_TDP_001",
                    TDP,
                    "America/Denver",
                    "America/Los_Angeles",
                    601,
                )
            ],
            _timezone_config(),
        )

        self.assertEqual(flags, [])

    def test_timezone_violation_allows_exact_ten_hour_tdp(self) -> None:
        flags = evaluate_rules(
            [
                _timezone_period(
                    "AAA_TDP_001",
                    TDP,
                    "America/Chicago",
                    "America/Los_Angeles",
                    600,
                )
            ],
            _timezone_config(),
        )

        self.assertEqual(flags, [])

    def test_timezone_violation_flags_two_hour_tdp_crossing_above_cap(self) -> None:
        flags = evaluate_rules(
            [
                _timezone_period(
                    "AAA_TDP_001",
                    TDP,
                    "America/Chicago",
                    "America/Los_Angeles",
                    601,
                )
            ],
            _timezone_config(),
        )

        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].code, "TIMEZONE_ADP_CAP_EXCEEDED")
        self.assertEqual(flags[0].metadata["observed_minutes"], 601)
        self.assertEqual(flags[0].metadata["limit_minutes"], 600)
        self.assertEqual(flags[0].metadata["timezone_delta_hours"], 2)
        self.assertEqual(flags[0].metadata["start_timezone"], "America/Chicago")
        self.assertEqual(flags[0].metadata["end_timezone"], "America/Los_Angeles")

    def test_timezone_violation_flags_three_hour_tdp_crossing_above_cap(self) -> None:
        flags = evaluate_rules(
            [
                _timezone_period(
                    "AAA_TDP_001",
                    TDP,
                    "America/New_York",
                    "America/Los_Angeles",
                    601,
                )
            ],
            _timezone_config(),
        )

        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0].code, "TIMEZONE_ADP_CAP_EXCEEDED")
        self.assertEqual(flags[0].metadata["timezone_delta_hours"], 3)

    def test_timezone_violation_ignores_gdp_crossing_above_cap(self) -> None:
        flags = evaluate_rules(
            [
                _timezone_period(
                    "AAA_GDP_001",
                    GDP,
                    "America/New_York",
                    "America/Los_Angeles",
                    601,
                )
            ],
            _timezone_config(),
        )

        self.assertEqual(flags, [])

    def test_late_night_duty_end_flags_effective_end_inside_window(self) -> None:
        flags = evaluate_rules(
            [
                _late_night_period(
                    "AAA_GDP_001",
                    datetime(2025, 1, 2, 1, 0, tzinfo=ZoneInfo("America/New_York")),
                ),
                _late_night_period(
                    "AAA_TDP_001",
                    datetime(2025, 1, 2, 5, 59, tzinfo=ZoneInfo("America/New_York")),
                    period_type=TDP,
                ),
            ],
            _late_night_config(),
        )

        self.assertEqual([flag.code for flag in flags], ["LATE_NIGHT_DUTY_END"] * 2)
        self.assertEqual(flags[0].metadata["observed_end_minutes"], 60)
        self.assertEqual(flags[0].metadata["window_start_minutes"], 60)
        self.assertEqual(flags[0].metadata["window_end_minutes"], 360)
        self.assertEqual(flags[0].metadata["end_timezone"], "America/New_York")
        self.assertEqual(flags[1].metadata["observed_end_minutes"], 359)

    def test_late_night_duty_end_ignores_effective_end_outside_window(self) -> None:
        flags = evaluate_rules(
            [
                _late_night_period(
                    "AAA_GDP_001",
                    datetime(2025, 1, 2, 0, 59, tzinfo=ZoneInfo("America/New_York")),
                ),
                _late_night_period(
                    "AAA_GDP_002",
                    datetime(2025, 1, 2, 6, 0, tzinfo=ZoneInfo("America/New_York")),
                ),
            ],
            _late_night_config(),
        )

        self.assertEqual(flags, [])


def _period(period_id: str, start: datetime, duration_minutes: int) -> DutyPeriod:
    end = start + timedelta(minutes=duration_minutes)
    return DutyPeriod(
        team="AAA",
        period_id=period_id,
        period_type=GDP,
        start=start,
        end=end,
        start_utc=start,
        end_utc=end,
        effective_start_utc=start,
        effective_end_utc=end,
        adp_minutes=duration_minutes,
        buffer_pre_minutes=0,
        buffer_post_minutes=0,
    )


def _late_night_period(
    period_id: str,
    effective_end: datetime,
    *,
    period_type: str = GDP,
) -> DutyPeriod:
    start = effective_end - timedelta(hours=2)
    return DutyPeriod(
        team="AAA",
        period_id=period_id,
        period_type=period_type,
        start=start,
        end=effective_end,
        start_utc=start.astimezone(timezone.utc),
        end_utc=effective_end.astimezone(timezone.utc),
        effective_start_utc=start.astimezone(timezone.utc),
        effective_end_utc=effective_end.astimezone(timezone.utc),
        adp_minutes=120,
        buffer_pre_minutes=0,
        buffer_post_minutes=0,
        start_timezone="America/New_York",
        end_timezone="America/New_York",
    )


def _timezone_period(
    period_id: str,
    period_type: str,
    start_timezone: str,
    end_timezone: str,
    adp_minutes: int,
) -> DutyPeriod:
    start_utc = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
    end_utc = start_utc + timedelta(hours=2)
    effective_end_utc = start_utc + timedelta(minutes=adp_minutes)
    return DutyPeriod(
        team="AAA",
        period_id=period_id,
        period_type=period_type,
        start=start_utc.astimezone(ZoneInfo(start_timezone)),
        end=end_utc.astimezone(ZoneInfo(end_timezone)),
        start_utc=start_utc,
        end_utc=end_utc,
        effective_start_utc=start_utc,
        effective_end_utc=effective_end_utc,
        adp_minutes=adp_minutes,
        buffer_pre_minutes=0,
        buffer_post_minutes=max(0, adp_minutes - 120),
        start_timezone=start_timezone,
        end_timezone=end_timezone,
        origin_city="Origin",
        destination_city="Destination",
    )


def _late_night_config():
    return replace(
        load_config(ROOT / "config" / "rules.yaml"),
        rules={
            "late_night_duty_end": RuleConfig(
                enabled=True,
                params={"start_minute_of_day": 60, "end_minute_of_day": 360},
            )
        },
    )


def _timezone_config():
    return replace(
        load_config(ROOT / "config" / "rules.yaml"),
        rules={
            "timezone_violation": RuleConfig(
                enabled=True,
                params={"minimum_timezone_delta_hours": 2, "limit_minutes": 600},
            )
        },
    )


def _dt(day: int) -> datetime:
    return datetime(2025, 1, day, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
