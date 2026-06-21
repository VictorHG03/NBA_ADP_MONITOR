from __future__ import annotations

from collections import defaultdict

from .models import GDP, DutyPeriod, Flag


def validate_calendar(periods: list[DutyPeriod]) -> list[Flag]:
    """Run data-quality checks that need the full league timeline."""
    flags: list[Flag] = []
    game_periods = [period for period in periods if period.period_type == GDP]
    by_match_key: dict[tuple[str, str, str], list[DutyPeriod]] = defaultdict(list)

    for period in game_periods:
        if not period.opponent:
            continue
        key = (period.team, period.opponent, period.start_utc.isoformat())
        by_match_key[key].append(period)

    for period in game_periods:
        if not period.opponent:
            continue
        counterpart_key = (period.opponent, period.team, period.start_utc.isoformat())
        counterparts = by_match_key.get(counterpart_key, [])
        if not counterparts:
            flags.append(
                _calendar_flag(
                    "MISSING_COUNTERPART_GAME",
                    period,
                    (
                        f"Game against {period.opponent} at {period.start_utc.isoformat()} "
                        "has no matching GDP row in the opponent CSV."
                    ),
                )
            )
            continue

        counterpart = counterparts[0]
        flags.extend(_compare_game_pair(period, counterpart))

    return flags


def _compare_game_pair(period: DutyPeriod, counterpart: DutyPeriod) -> list[Flag]:
    flags: list[Flag] = []
    related = [counterpart.period_id]

    if period.host_city != counterpart.host_city:
        flags.append(
            _calendar_flag(
                "GAME_HOST_CITY_MISMATCH",
                period,
                (
                    f"Host city is '{period.host_city}', but counterpart "
                    f"{counterpart.period_id} has '{counterpart.host_city}'."
                ),
                related=related,
            )
        )

    if period.home_away == counterpart.home_away:
        flags.append(
            _calendar_flag(
                "GAME_HOME_AWAY_MISMATCH",
                period,
                (
                    f"home_away is '{period.home_away}', but counterpart "
                    f"{counterpart.period_id} also has '{counterpart.home_away}'."
                ),
                related=related,
            )
        )

    if period.end_utc != counterpart.end_utc:
        flags.append(
            _calendar_flag(
                "GAME_END_TIME_MISMATCH",
                period,
                (
                    f"End time is {period.end_utc.isoformat()}, but counterpart "
                    f"{counterpart.period_id} ends at {counterpart.end_utc.isoformat()}."
                ),
                related=related,
            )
        )

    return flags


def _calendar_flag(
    code: str,
    period: DutyPeriod,
    message: str,
    related: list[str] | None = None,
) -> Flag:
    return Flag(
        code=code,
        team=period.team,
        period_id=period.period_id,
        period_type=period.period_type,
        message=message,
        related_period_ids=related or [],
        source_file=period.source_file,
        source_row=period.source_row,
    )
