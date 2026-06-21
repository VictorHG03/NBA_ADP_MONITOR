from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .models import BufferConfig, PERIOD_TYPES


class ConfigError(ValueError):
    """Raised when the YAML configuration is invalid."""


@dataclass(frozen=True)
class RuleConfig:
    enabled: bool
    params: dict[str, int]


@dataclass(frozen=True)
class TravelConfig:
    earth_radius_miles: float
    cruise_speed_mph: float
    flight_operational_buffer_minutes: int
    target_arrival_before_event_minutes: int


@dataclass(frozen=True)
class MonitorConfig:
    default_buffers: dict[str, BufferConfig]
    travel: TravelConfig
    rules: dict[str, RuleConfig]
    valid_teams: set[str]

    def buffer_for(self, _team: str, period_type: str) -> BufferConfig:
        period_type = period_type.upper()
        return self.default_buffers[period_type]

    def enabled_rule(self, name: str) -> RuleConfig | None:
        rule = self.rules.get(name)
        if rule is None or not rule.enabled:
            return None
        return rule


def load_config(path: str | Path) -> MonitorConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    default_buffers = _parse_default_buffers(raw.get("default_buffers"))
    travel = _parse_travel_config(raw.get("travel", {}))
    rules = _parse_rules(raw.get("rules", {}))
    valid_teams = {str(team).upper() for team in raw.get("valid_teams", [])}

    return MonitorConfig(
        default_buffers=default_buffers,
        travel=travel,
        rules=rules,
        valid_teams=valid_teams,
    )


def _parse_default_buffers(raw: Any) -> dict[str, BufferConfig]:
    if not isinstance(raw, dict):
        raise ConfigError("default_buffers must be a mapping with GDP and TDP keys.")

    buffers: dict[str, BufferConfig] = {}
    for period_type in PERIOD_TYPES:
        if period_type not in raw:
            raise ConfigError(f"default_buffers.{period_type} is required.")
        buffers[period_type] = _parse_buffer(
            raw[period_type],
            f"default_buffers.{period_type}",
        )
    return buffers


def _parse_buffer(raw: Any, label: str) -> BufferConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"{label} must be a mapping.")
    try:
        pre_minutes = int(raw["pre_minutes"])
        post_minutes = int(raw["post_minutes"])
    except KeyError as exc:
        raise ConfigError(f"{label}.{exc.args[0]} is required.") from exc
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} values must be integers.") from exc

    if pre_minutes < 0 or post_minutes < 0:
        raise ConfigError(f"{label} values must be positive or zero.")

    return BufferConfig(pre_minutes=pre_minutes, post_minutes=post_minutes)


def _parse_travel_config(raw: Any) -> TravelConfig:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("travel must be a mapping.")

    earth_radius_miles = _parse_positive_float(
        raw,
        "earth_radius_miles",
        default=3956.0,
        label="travel.earth_radius_miles",
    )
    cruise_speed_mph = _parse_positive_float(
        raw,
        "cruise_speed_mph",
        default=518.0,
        label="travel.cruise_speed_mph",
    )
    flight_operational_buffer_minutes = _parse_non_negative_int(
        raw,
        "flight_operational_buffer_minutes",
        default=30,
        label="travel.flight_operational_buffer_minutes",
    )
    target_arrival_before_event_minutes = _parse_non_negative_int(
        raw,
        "target_arrival_before_event_minutes",
        default=1080,
        label="travel.target_arrival_before_event_minutes",
    )

    return TravelConfig(
        earth_radius_miles=earth_radius_miles,
        cruise_speed_mph=cruise_speed_mph,
        flight_operational_buffer_minutes=flight_operational_buffer_minutes,
        target_arrival_before_event_minutes=target_arrival_before_event_minutes,
    )


def _parse_positive_float(
    raw: dict[str, Any],
    key: str,
    *,
    default: float,
    label: str,
) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool):
        raise ConfigError(f"{label} must be a positive number.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} must be a positive number.") from exc
    if parsed <= 0:
        raise ConfigError(f"{label} must be greater than zero.")
    return parsed


def _parse_non_negative_int(
    raw: dict[str, Any],
    key: str,
    *,
    default: int,
    label: str,
) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool):
        raise ConfigError(f"{label} must be an integer.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} must be an integer.") from exc
    if parsed < 0:
        raise ConfigError(f"{label} must be positive or zero.")
    return parsed


def _parse_rules(raw: Any) -> dict[str, RuleConfig]:
    if not isinstance(raw, dict):
        raise ConfigError("rules must be a mapping.")

    rules: dict[str, RuleConfig] = {}
    for name, value in raw.items():
        name = str(name)
        if isinstance(value, dict):
            rules[name] = _parse_rule_config(name, value)
        else:
            raise ConfigError(
                f"rules.{name} must be a mapping with enabled and rule parameters."
            )
    return rules


def _parse_rule_config(name: str, raw: dict[str, Any]) -> RuleConfig:
    if "enabled" not in raw:
        raise ConfigError(f"rules.{name}.enabled is required.")
    if not isinstance(raw["enabled"], bool):
        raise ConfigError(f"rules.{name}.enabled must be true or false.")

    params: dict[str, int] = {}
    for param_name, param_value in raw.items():
        if param_name == "enabled":
            continue
        if isinstance(param_value, bool):
            raise ConfigError(f"rules.{name}.{param_name} must be an integer.")
        try:
            parsed = int(param_value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"rules.{name}.{param_name} must be an integer.") from exc
        if parsed < 0:
            raise ConfigError(f"rules.{name}.{param_name} must be positive or zero.")
        params[str(param_name)] = parsed

    return RuleConfig(enabled=raw["enabled"], params=params)
