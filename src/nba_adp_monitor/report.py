from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import DutyPeriod, Flag


def write_reports(
    flags: list[Flag],
    periods: list[DutyPeriod],
    output_dir: str | Path,
) -> tuple[Path, Path]:
    reports_dir = Path(output_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    flags_path = reports_dir / "flags.csv"
    summary_path = reports_dir / "summary.json"
    write_flags_csv(flags, flags_path)
    write_summary_json(flags, periods, summary_path)
    return flags_path, summary_path


def write_flags_csv(flags: list[Flag], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "code",
                "team",
                "period_id",
                "period_type",
                "related_period_ids",
                "source_file",
                "source_row",
                "message",
                "metadata",
            ],
        )
        writer.writeheader()
        for flag in flags:
            writer.writerow(
                {
                    "code": flag.code,
                    "team": flag.team,
                    "period_id": flag.period_id,
                    "period_type": flag.period_type or "",
                    "related_period_ids": ";".join(flag.related_period_ids),
                    "source_file": str(flag.source_file or ""),
                    "source_row": flag.source_row or "",
                    "message": flag.message,
                    "metadata": json.dumps(flag.metadata, sort_keys=True),
                }
            )


def write_summary_json(flags: list[Flag], periods: list[DutyPeriod], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "period_count": len(periods),
        "flag_count": len(flags),
        "periods_by_team": dict(Counter(period.team for period in periods)),
        "flags_by_team": dict(Counter(flag.team for flag in flags)),
        "flags_by_code": dict(Counter(flag.code for flag in flags)),
    }
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
