from __future__ import annotations

import argparse
from pathlib import Path

from .config import ConfigError, load_config
from .ingest import IngestError, load_team_directory
from .report import write_reports
from .rules import evaluate_rules
from .validators import validate_calendar


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze NBA team duty periods and report ADP rule flags."
    )
    parser.add_argument(
        "input_dir",
        type=Path,
        help="Directory containing one CSV per team.",
    )
    parser.add_argument(
        "--rules",
        required=True,
        type=Path,
        help="Path to the rules YAML file.",
    )
    parser.add_argument(
        "--out",
        default=Path("reports"),
        type=Path,
        help="Output directory for flags.csv and summary.json.",
    )
    args = parser.parse_args()

    try:
        config = load_config(args.rules)
        periods = load_team_directory(args.input_dir, config)
        flags = validate_calendar(periods)
        flags.extend(evaluate_rules(periods, config))
        flags_path, summary_path = write_reports(flags, periods, args.out)
    except (ConfigError, IngestError) as exc:
        print(f"Error: {exc}")
        return 1

    print(f"Loaded {len(periods)} duty periods.")
    print(f"Generated {len(flags)} flags.")
    print(f"Flags report: {flags_path}")
    print(f"Summary report: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
