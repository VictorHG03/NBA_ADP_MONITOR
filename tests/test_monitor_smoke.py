from __future__ import annotations

import unittest
from collections import Counter
from pathlib import Path

from nba_adp_monitor.config import load_config
from nba_adp_monitor.ingest import load_team_directory
from nba_adp_monitor.rules import evaluate_rules
from nba_adp_monitor.validators import validate_calendar


ROOT = Path(__file__).resolve().parents[1]


class MonitorSmokeTest(unittest.TestCase):
    def test_sample_data_generates_expected_flags(self) -> None:
        config = load_config(ROOT / "config" / "rules.yaml")
        periods = load_team_directory(ROOT / "data" / "teams", config)
        flags = validate_calendar(periods)
        flags.extend(evaluate_rules(periods, config))

        codes = {flag.code for flag in flags}
        by_team: dict[str, Counter[str]] = {}
        for period in periods:
            by_team.setdefault(period.team, Counter())[period.period_type] += 1

        self.assertEqual(len(periods), 4173)
        self.assertEqual(len(by_team), 30)
        self.assertTrue(all(counts["GDP"] == 82 for counts in by_team.values()))
        self.assertIn("DUTY_PERIOD_OVERLAP", codes)
        self.assertIn("MIN_REST_VIOLATION", codes)
        self.assertNotIn("LOW_REST_AFTER_TRAVEL_BEFORE_GAME", codes)
        self.assertIn("MAX_CONSECUTIVE_DUTY_DAYS_EXCEEDED", codes)


if __name__ == "__main__":
    unittest.main()
