from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Callable

from .config import ConfigError, MonitorConfig, RuleConfig
from .models import GDP, TDP, DutyPeriod, Flag

RuleEvaluator = Callable[[list[DutyPeriod], RuleConfig], list[Flag]]


@dataclass(frozen=True)
class RuleDefinition:
    name: str
    required_params: frozenset[str]
    evaluator: RuleEvaluator


def evaluate_rules(periods: list[DutyPeriod], config: MonitorConfig) -> list[Flag]:
    validate_rule_configs(config.rules)

    flags: list[Flag] = []
    by_team: dict[str, list[DutyPeriod]] = defaultdict(list)
    for period in periods:
        by_team[period.team].append(period)

    for team_periods in by_team.values():
        ordered = sorted(team_periods, key=lambda item: item.effective_start_utc)
        for definition in RULE_DEFINITIONS.values():
            rule = config.enabled_rule(definition.name)
            if rule is not None:
                flags.extend(definition.evaluator(ordered, rule))

    return flags


def validate_rule_configs(rules: dict[str, RuleConfig]) -> None:
    configured_names = set(rules)
    known_names = set(RULE_DEFINITIONS)

    unknown = sorted(configured_names - known_names)
    if unknown:
        expected = ", ".join(sorted(known_names))
        raise ConfigError(f"Unknown rule '{unknown[0]}'. Expected one of: {expected}")

    for name, rule in rules.items():
        expected_params = RULE_DEFINITIONS[name].required_params
        configured_params = set(rule.params)

        missing = sorted(expected_params - configured_params)
        if missing:
            raise ConfigError(
                f"rules.{name} is missing required parameters: {', '.join(missing)}"
            )

        extra = sorted(configured_params - expected_params)
        if extra:
            raise ConfigError(
                f"rules.{name} has unknown parameters: {', '.join(extra)}"
            )


def _max_single_adp(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    limit = rule.params["limit_minutes"]

    flags: list[Flag] = []
    for period in periods:
        if period.adp_minutes > limit:
            flags.append(
                _flag(
                    "MAX_SINGLE_ADP_EXCEEDED",
                    period,
                    (
                        f"ADP is {period.adp_minutes} minutes, above the "
                        f"{limit} minute single-period limit."
                    ),
                    observed_minutes=period.adp_minutes,
                    limit_minutes=limit,
                )
            )
    return flags


def _minimum_rest(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    limit = rule.params["minimum_minutes"]

    flags: list[Flag] = []
    for previous, current in zip(periods, periods[1:]):
        rest_minutes = int(
            (current.effective_start_utc - previous.effective_end_utc).total_seconds()
            // 60
        )
        if rest_minutes < limit:
            code = "DUTY_PERIOD_OVERLAP" if rest_minutes < 0 else "MIN_REST_VIOLATION"
            flags.append(
                _flag(
                    code,
                    current,
                    (
                        f"Rest after {previous.period_id} is {rest_minutes} minutes, "
                        f"below the {limit} minute minimum."
                    ),
                    related=[previous.period_id],
                    observed_minutes=rest_minutes,
                    limit_minutes=limit,
                )
            )
    return flags


def _minimum_rest_after_travel_before_game(
    periods: list[DutyPeriod],
    rule: RuleConfig,
) -> list[Flag]:
    limit = rule.params["minimum_minutes"]

    flags: list[Flag] = []
    for previous, current in zip(periods, periods[1:]):
        if previous.period_type != TDP or current.period_type != GDP:
            continue
        rest_minutes = int(
            (current.effective_start_utc - previous.effective_end_utc).total_seconds()
            // 60
        )
        if rest_minutes < limit:
            flags.append(
                _flag(
                    "LOW_REST_AFTER_TRAVEL_BEFORE_GAME",
                    current,
                    (
                        f"Rest after travel period {previous.period_id} before game "
                        f"is {rest_minutes} minutes, below the {limit} minute minimum."
                    ),
                    related=[previous.period_id],
                    observed_minutes=rest_minutes,
                    limit_minutes=limit,
                )
            )
    return flags


def _timezone_violation(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    minimum_delta_hours = rule.params["minimum_timezone_delta_hours"]
    limit = rule.params["limit_minutes"]

    flags: list[Flag] = []
    for period in periods:
        if period.period_type != TDP:
            continue

        timezone_delta_hours = _timezone_delta_hours(period)
        if timezone_delta_hours >= minimum_delta_hours and period.adp_minutes > limit:
            flags.append(
                _flag(
                    "TIMEZONE_ADP_CAP_EXCEEDED",
                    period,
                    (
                        f"TDP crosses a {timezone_delta_hours:g} hour timezone "
                        f"delta and ADP is {period.adp_minutes} minutes, above "
                        f"the {limit} minute limit."
                    ),
                    observed_minutes=period.adp_minutes,
                    limit_minutes=limit,
                    timezone_delta_hours=timezone_delta_hours,
                    start_timezone=period.start_timezone,
                    end_timezone=period.end_timezone,
                )
            )
    return flags


def _timezone_delta_hours(period: DutyPeriod) -> int | float:
    start_offset = period.start.utcoffset()
    end_offset = period.end.utcoffset()
    if start_offset is None or end_offset is None:
        return 0

    delta_hours = abs((end_offset - start_offset).total_seconds()) / 3600
    if delta_hours.is_integer():
        return int(delta_hours)
    return delta_hours


def _late_night_duty_end(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    start_minutes = rule.params["start_minute_of_day"]
    end_minutes = rule.params["end_minute_of_day"]

    flags: list[Flag] = []
    for period in periods:
        local_end = _local_effective_end(period)
        end_minute = local_end.hour * 60 + local_end.minute
        if start_minutes <= end_minute < end_minutes:
            flags.append(
                _flag(
                    "LATE_NIGHT_DUTY_END",
                    period,
                    (
                        f"Effective duty ends at {_format_clock(end_minute)} local "
                        f"time, inside the late-night window "
                        f"{_format_clock(start_minutes)}-{_format_clock(end_minutes)}."
                    ),
                    observed_end_minutes=end_minute,
                    window_start_minutes=start_minutes,
                    window_end_minutes=end_minutes,
                    end_timezone=period.end_timezone,
                )
            )
    return flags


def _local_effective_end(period: DutyPeriod):
    end_timezone = period.end.tzinfo
    if end_timezone is None:
        return period.effective_end_utc
    return period.effective_end_utc.astimezone(end_timezone)


def _format_clock(minutes: int) -> str:
    hours, minute = divmod(minutes, 60)
    return f"{hours:02d}:{minute:02d}"


def _weekly_adp_cap(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    return _rolling_adp(periods, rule, code="WEEKLY_ADP_CAP_EXCEEDED")


def _monthly_adp_cap(periods: list[DutyPeriod], rule: RuleConfig) -> list[Flag]:
    return _rolling_adp(periods, rule, code="MONTHLY_ADP_CAP_EXCEEDED")


def _rolling_adp(
    periods: list[DutyPeriod],
    rule: RuleConfig,
    *,
    code: str,
) -> list[Flag]:
    window_hours = rule.params["window_hours"]
    limit = rule.params["limit_minutes"]

    flags: list[Flag] = []
    window = timedelta(hours=window_hours)
    for current in periods:
        window_start = current.effective_end_utc - window
        included = [
            period
            for period in periods
            if window_start <= period.effective_start_utc <= current.effective_end_utc
        ]
        total = sum(period.adp_minutes for period in included)
        if total > limit:
            flags.append(
                _flag(
                    code,
                    current,
                    (
                        f"Cumulative ADP in the previous {window_hours} hours "
                        f"is {total} minutes, above the {limit} minute limit."
                    ),
                    related=[
                        period.period_id
                        for period in included
                        if period.period_id != current.period_id
                    ],
                    observed_minutes=total,
                    limit_minutes=limit,
                    window_hours=window_hours,
                )
            )
    return flags


def _max_consecutive_duty_days(
    periods: list[DutyPeriod], rule: RuleConfig
) -> list[Flag]:
    limit = rule.params["limit_days"]

    periods_by_date: dict[str, list[DutyPeriod]] = defaultdict(list)
    for period in periods:
        periods_by_date[period.duty_date].append(period)

    dates = sorted(periods_by_date)
    flags: list[Flag] = []
    streak: list[str] = []
    previous_date = None
    for date_text in dates:
        date_value = periods_by_date[date_text][0].start.date()
        if previous_date is None or (date_value - previous_date).days == 1:
            streak.append(date_text)
        else:
            streak = [date_text]
        previous_date = date_value

        if len(streak) > limit:
            current_period = sorted(
                periods_by_date[date_text],
                key=lambda item: item.effective_start_utc,
            )[0]
            related = [
                period.period_id
                for duty_date in streak[:-1]
                for period in periods_by_date[duty_date]
            ]
            flags.append(
                _flag(
                    "MAX_CONSECUTIVE_DUTY_DAYS_EXCEEDED",
                    current_period,
                    (
                        f"Duty streak reached {len(streak)} consecutive days, "
                        f"above the {limit} day limit."
                    ),
                    related=related,
                    observed_days=len(streak),
                    limit_days=limit,
                )
            )
    return flags


def _flag(
    code: str,
    period: DutyPeriod,
    message: str,
    related: list[str] | None = None,
    **metadata: Any,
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
        metadata=metadata,
    )


RULE_DEFINITIONS = {
    "max_single_adp": RuleDefinition(
        name="max_single_adp",
        required_params=frozenset({"limit_minutes"}),
        evaluator=_max_single_adp,
    ),
    "min_rest_between_periods": RuleDefinition(
        name="min_rest_between_periods",
        required_params=frozenset({"minimum_minutes"}),
        evaluator=_minimum_rest,
    ),
    "min_rest_after_travel_before_game": RuleDefinition(
        name="min_rest_after_travel_before_game",
        required_params=frozenset({"minimum_minutes"}),
        evaluator=_minimum_rest_after_travel_before_game,
    ),
    "timezone_violation": RuleDefinition(
        name="timezone_violation",
        required_params=frozenset({"minimum_timezone_delta_hours", "limit_minutes"}),
        evaluator=_timezone_violation,
    ),
    "late_night_duty_end": RuleDefinition(
        name="late_night_duty_end",
        required_params=frozenset(
            {"start_minute_of_day", "end_minute_of_day"}
        ),
        evaluator=_late_night_duty_end,
    ),
    "weekly_adp_cap": RuleDefinition(
        name="weekly_adp_cap",
        required_params=frozenset({"window_hours", "limit_minutes"}),
        evaluator=_weekly_adp_cap,
    ),
    "monthly_adp_cap": RuleDefinition(
        name="monthly_adp_cap",
        required_params=frozenset({"window_hours", "limit_minutes"}),
        evaluator=_monthly_adp_cap,
    ),
    "max_consecutive_duty_days": RuleDefinition(
        name="max_consecutive_duty_days",
        required_params=frozenset({"limit_days"}),
        evaluator=_max_consecutive_duty_days,
    ),
}
