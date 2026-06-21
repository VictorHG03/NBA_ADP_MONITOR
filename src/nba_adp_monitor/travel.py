from __future__ import annotations

import datetime
import math
from dataclasses import dataclass

Coordinate = tuple[float, float]

EARTH_RADIUS_MILES = 3956.0
ULTRA_SHORT_ROUTE_THRESHOLD_MILES = 250.0
ULTRA_SHORT_BLOCK_SPEED_MPH = 280.0
STANDARD_BLOCK_SPEED_MPH = 518.0
STANDARD_CLIMB_DESCENT_PENALTY_HOURS = 0.65
TAXI_BUFFER_HOURS = 0.5

NBA_ARENA_COORDINATES: dict[str, Coordinate] = {
    "ATL": (33.75722, -84.39639),
    "BOS": (42.36639, -71.06222),
    "BKN": (40.6826611, -73.9752250),
    "CHA": (35.22500, -80.83917),
    "CHI": (41.88056, -87.67417),
    "CLE": (41.49639, -81.68806),
    "DAL": (32.79056, -96.81028),
    "DEN": (39.74861, -105.00750),
    "DET": (42.34111, -83.05500),
    "GSW": (37.76806, -122.38750),
    "HOU": (29.75083, -95.36222),
    "IND": (39.76389, -86.15556),
    "LAC": (33.94510, -118.34310),
    "LAL": (34.04306, -118.26722),
    "MEM": (35.13833, -90.05056),
    "MIA": (25.78139, -80.18806),
    "MIL": (43.045028, -87.918167),
    "MIN": (44.97944, -93.27611),
    "NOP": (29.94889, -90.08194),
    "NYK": (40.75056, -73.99361),
    "OKC": (35.46333, -97.51500),
    "ORL": (28.53917, -81.38361),
    "PHI": (39.90111, -75.17194),
    "PHX": (33.44583, -112.07139),
    "POR": (45.53167, -122.66667),
    "SAC": (38.580361, -121.499611),
    "SAS": (29.42694, -98.43750),
    "TOR": (43.64333, -79.37917),
    "UTA": (40.76833, -111.90111),
    "WAS": (38.89806, -77.02083),
}

NBA_TEAM_TRAVEL_MARKETS: dict[str, str] = {
    "ATL": "ATLANTA",
    "BOS": "BOSTON",
    "BKN": "NEW_YORK",
    "CHA": "CHARLOTTE",
    "CHI": "CHICAGO",
    "CLE": "CLEVELAND",
    "DAL": "DALLAS",
    "DEN": "DENVER",
    "DET": "DETROIT",
    "GSW": "SAN_FRANCISCO",
    "HOU": "HOUSTON",
    "IND": "INDIANAPOLIS",
    "LAC": "LOS_ANGELES",
    "LAL": "LOS_ANGELES",
    "MEM": "MEMPHIS",
    "MIA": "MIAMI",
    "MIL": "MILWAUKEE",
    "MIN": "MINNEAPOLIS",
    "NOP": "NEW_ORLEANS",
    "NYK": "NEW_YORK",
    "OKC": "OKLAHOMA_CITY",
    "ORL": "ORLANDO",
    "PHI": "PHILADELPHIA",
    "PHX": "PHOENIX",
    "POR": "PORTLAND",
    "SAC": "SACRAMENTO",
    "SAS": "SAN_ANTONIO",
    "TOR": "TORONTO",
    "UTA": "SALT_LAKE_CITY",
    "WAS": "WASHINGTON",
}

TRAVEL_MARKET_COORDINATES: dict[str, Coordinate] = {
    "ATLANTA": NBA_ARENA_COORDINATES["ATL"],
    "BOSTON": NBA_ARENA_COORDINATES["BOS"],
    "BROOKLYN": NBA_ARENA_COORDINATES["BKN"],
    "CHARLOTTE": NBA_ARENA_COORDINATES["CHA"],
    "CHICAGO": NBA_ARENA_COORDINATES["CHI"],
    "CLEVELAND": NBA_ARENA_COORDINATES["CLE"],
    "DALLAS": NBA_ARENA_COORDINATES["DAL"],
    "DENVER": NBA_ARENA_COORDINATES["DEN"],
    "DETROIT": NBA_ARENA_COORDINATES["DET"],
    "HOUSTON": NBA_ARENA_COORDINATES["HOU"],
    "INDIANAPOLIS": NBA_ARENA_COORDINATES["IND"],
    "LAS_VEGAS": (36.10278, -115.17833),
    "LOS_ANGELES": NBA_ARENA_COORDINATES["LAL"],
    "MEMPHIS": NBA_ARENA_COORDINATES["MEM"],
    "MIAMI": NBA_ARENA_COORDINATES["MIA"],
    "MILWAUKEE": NBA_ARENA_COORDINATES["MIL"],
    "MINNEAPOLIS": NBA_ARENA_COORDINATES["MIN"],
    "NEW_ORLEANS": NBA_ARENA_COORDINATES["NOP"],
    "NEW_YORK": NBA_ARENA_COORDINATES["NYK"],
    "OKLAHOMA_CITY": NBA_ARENA_COORDINATES["OKC"],
    "ORLANDO": NBA_ARENA_COORDINATES["ORL"],
    "PHILADELPHIA": NBA_ARENA_COORDINATES["PHI"],
    "PHOENIX": NBA_ARENA_COORDINATES["PHX"],
    "PORTLAND": NBA_ARENA_COORDINATES["POR"],
    "SACRAMENTO": NBA_ARENA_COORDINATES["SAC"],
    "SALT_LAKE_CITY": NBA_ARENA_COORDINATES["UTA"],
    "SAN_ANTONIO": NBA_ARENA_COORDINATES["SAS"],
    "SAN_FRANCISCO": NBA_ARENA_COORDINATES["GSW"],
    "TORONTO": NBA_ARENA_COORDINATES["TOR"],
    "WASHINGTON": NBA_ARENA_COORDINATES["WAS"],
}

TRAVEL_MARKET_GROUPS: dict[str, str] = {
    **{market: market for market in TRAVEL_MARKET_COORDINATES},
    "BROOKLYN": "NEW_YORK",
    "LAC": "LOS_ANGELES",
    "LAL": "LOS_ANGELES",
    "NYK": "NEW_YORK",
    "BKN": "NEW_YORK",
}


class TravelRouteError(ValueError):
    """Raised when a travel route cannot be mapped to a supported market."""


@dataclass(frozen=True)
class TravelTdpBreakdown:
    """Breakdown of a TDP route into flight, penalty, and taxi components."""

    distance_miles: float
    flight_duration: datetime.timedelta
    penalty_duration: datetime.timedelta
    taxi_duration: datetime.timedelta
    tdp_duration: datetime.timedelta


def _calculate_great_circle_distance(
    coord1: Coordinate,
    coord2: Coordinate,
    *,
    earth_radius_miles: float = EARTH_RADIUS_MILES,
) -> float:
    """Calculate the great-circle distance between two coordinates.

    Args:
        coord1: The origin coordinate as ``(latitude, longitude)`` in degrees.
        coord2: The destination coordinate as ``(latitude, longitude)`` in degrees.
        earth_radius_miles: Earth radius to use for the distance calculation.

    Returns:
        The great-circle distance in miles.
    """
    lat1, lon1 = coord1
    lat2, lon2 = coord2

    lat1_radians = math.radians(lat1)
    lon1_radians = math.radians(lon1)
    lat2_radians = math.radians(lat2)
    lon2_radians = math.radians(lon2)

    delta_latitude = lat2_radians - lat1_radians
    delta_longitude = lon2_radians - lon1_radians

    haversine_value = (
        math.sin(delta_latitude / 2.0) ** 2
        + math.cos(lat1_radians)
        * math.cos(lat2_radians)
        * math.sin(delta_longitude / 2.0) ** 2
    )
    central_angle = 2.0 * math.asin(min(1.0, math.sqrt(haversine_value)))
    return earth_radius_miles * central_angle


def _calculate_flight_duration(
    distance_miles: float,
) -> datetime.timedelta:
    """Calculate realistic block time for an NBA charter flight.

    Args:
        distance_miles: Great-circle flight distance in miles.

    Returns:
        A realistic block-time duration including climb/descent and taxi buffers.
    """
    if distance_miles < ULTRA_SHORT_ROUTE_THRESHOLD_MILES:
        flight_hours = distance_miles / ULTRA_SHORT_BLOCK_SPEED_MPH
        penalty_hours = 0.0
    else:
        flight_hours = distance_miles / STANDARD_BLOCK_SPEED_MPH
        penalty_hours = STANDARD_CLIMB_DESCENT_PENALTY_HOURS
    return datetime.timedelta(hours=flight_hours + penalty_hours + TAXI_BUFFER_HOURS)


def calculate_tdp_breakdown_between_markets(
    origin_market: str,
    destination_market: str,
) -> TravelTdpBreakdown:
    """Calculate a route breakdown for the TDP between two supported markets."""
    origin_key = _normalize_market_key(origin_market)
    destination_key = _normalize_market_key(destination_market)

    if _market_group(origin_key) == _market_group(destination_key):
        zero = datetime.timedelta(0)
        return TravelTdpBreakdown(
            distance_miles=0.0,
            flight_duration=zero,
            penalty_duration=zero,
            taxi_duration=zero,
            tdp_duration=zero,
        )

    distance_miles = _calculate_great_circle_distance(
        _market_coordinate(origin_key),
        _market_coordinate(destination_key),
    )

    if distance_miles < ULTRA_SHORT_ROUTE_THRESHOLD_MILES:
        flight_duration = datetime.timedelta(
            hours=distance_miles / ULTRA_SHORT_BLOCK_SPEED_MPH
        )
        penalty_duration = datetime.timedelta(0)
    else:
        flight_duration = datetime.timedelta(
            hours=distance_miles / STANDARD_BLOCK_SPEED_MPH
        )
        penalty_duration = datetime.timedelta(
            hours=STANDARD_CLIMB_DESCENT_PENALTY_HOURS
        )

    taxi_duration = datetime.timedelta(hours=TAXI_BUFFER_HOURS)
    tdp_duration = flight_duration + penalty_duration + taxi_duration
    return TravelTdpBreakdown(
        distance_miles=distance_miles,
        flight_duration=flight_duration,
        penalty_duration=penalty_duration,
        taxi_duration=taxi_duration,
        tdp_duration=tdp_duration,
    )


def calculate_adp_duration(
    tdp_duration: datetime.timedelta,
    *,
    pre_minutes: int,
    post_minutes: int,
) -> datetime.timedelta:
    """Calculate ADP by adding configured pre and post buffers to a TDP."""
    return tdp_duration + datetime.timedelta(minutes=pre_minutes + post_minutes)


def calculate_total_tdp(origin_team: str, dest_team: str) -> datetime.timedelta:
    """Compatibility wrapper that returns the TDP between two team acronyms."""
    origin_code = origin_team.strip().upper()
    destination_code = dest_team.strip().upper()

    origin_coordinate = _team_coordinate(origin_code)
    destination_coordinate = _team_coordinate(destination_code)

    if (
        NBA_TEAM_TRAVEL_MARKETS[origin_code]
        == NBA_TEAM_TRAVEL_MARKETS[destination_code]
    ):
        return datetime.timedelta(0)

    distance_miles = _calculate_great_circle_distance(
        origin_coordinate,
        destination_coordinate,
    )
    return _calculate_flight_duration(distance_miles)


def calculate_tdp_duration(
    origin_team: str,
    dest_team: str,
    **_ignored: object,
) -> datetime.timedelta:
    """Compatibility wrapper for the TDP between two team acronyms."""
    return calculate_total_tdp(origin_team, dest_team)


def calculate_tdp_duration_between_markets(
    origin_market: str,
    destination_market: str,
    **_ignored: object,
) -> datetime.timedelta:
    """Calculate the TDP between supported markets.

    Args:
        origin_market: Origin city, market, or team acronym.
        destination_market: Destination city, market, or team acronym.

    Returns:
        Travel duty period for the route itself: flight, penalty, and taxi.

    Raises:
        TravelRouteError: If either market is unsupported.
    """
    return calculate_tdp_breakdown_between_markets(
        origin_market,
        destination_market,
    ).tdp_duration


def calculate_tdp_window_between_markets(
    origin_market: str,
    destination_market: str,
    *,
    previous_event_end_utc: datetime.datetime | None,
    next_event_start_utc: datetime.datetime,
    target_arrival_before_event_minutes: int,
) -> tuple[datetime.datetime, datetime.datetime]:
    """Calculate a TDP window from route and neighboring event context.

    The window is anchored to the next event, not to any TDP timestamp loaded
    from CSV. If the target window would start before the previous event ends,
    the travel window starts immediately after that previous event and arrives
    as soon as the calculated route duration allows. ADP pre/post buffers are
    not applied here.

    Args:
        origin_market: Origin city, market, or team acronym.
        destination_market: Destination city, market, or team acronym.
        previous_event_end_utc: End time of the previous scheduled event.
        next_event_start_utc: Start time of the next scheduled event.
        target_arrival_before_event_minutes: Target arrival lead before the next event.
    Returns:
        The calculated TDP ``(start_utc, end_utc)``.

    Raises:
        TravelRouteError: If either market is unsupported.
    """
    tdp_duration = calculate_tdp_duration_between_markets(
        origin_market, destination_market
    )
    target_end_utc = next_event_start_utc - datetime.timedelta(
        minutes=target_arrival_before_event_minutes,
    )
    target_start_utc = target_end_utc - tdp_duration

    if previous_event_end_utc is not None and target_start_utc < previous_event_end_utc:
        target_start_utc = previous_event_end_utc
        target_end_utc = target_start_utc + tdp_duration

    return target_start_utc, target_end_utc


def _team_coordinate(team_code: str) -> Coordinate:
    """Return the arena coordinate for a validated NBA team acronym."""
    try:
        return NBA_ARENA_COORDINATES[team_code]
    except KeyError as exc:
        valid_codes = ", ".join(sorted(NBA_ARENA_COORDINATES))
        raise TravelRouteError(
            f"Unknown NBA team acronym '{team_code}'. Expected one of: {valid_codes}"
        ) from exc


def _market_coordinate(market_key: str) -> Coordinate:
    if market_key in NBA_ARENA_COORDINATES:
        return NBA_ARENA_COORDINATES[market_key]
    try:
        return TRAVEL_MARKET_COORDINATES[market_key]
    except KeyError as exc:
        supported = ", ".join(sorted(TRAVEL_MARKET_COORDINATES))
        raise TravelRouteError(
            f"Unknown travel market '{market_key}'. Expected one of: {supported}"
        ) from exc


def _market_group(market_key: str) -> str:
    if market_key in NBA_TEAM_TRAVEL_MARKETS:
        return NBA_TEAM_TRAVEL_MARKETS[market_key]
    return TRAVEL_MARKET_GROUPS.get(market_key, market_key)


def _normalize_market_key(value: str) -> str:
    normalized = "_".join(value.strip().upper().replace(".", "").split())
    aliases = {
        "WASHINGTON_DC": "WASHINGTON",
        "WASHINGTON_D_C": "WASHINGTON",
    }
    return aliases.get(normalized, normalized)


def _format_timedelta(duration: datetime.timedelta) -> str:
    """Format a timedelta as HH:MM:SS."""
    total_seconds = round(duration.total_seconds())
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


if __name__ == "__main__":
    demo_routes = [("NYK", "PHI"), ("BOS", "LAL")]

    for origin_team, destination_team in demo_routes:
        breakdown = calculate_tdp_breakdown_between_markets(
            origin_team, destination_team
        )
        adp_duration = calculate_adp_duration(
            breakdown.tdp_duration,
            pre_minutes=90,
            post_minutes=60,
        )

        print(
            f"{origin_team} -> {destination_team} distance: {breakdown.distance_miles:.2f} miles"
        )
        print(
            f"{origin_team} -> {destination_team} flight: {_format_timedelta(breakdown.flight_duration)}"
        )
        print(
            f"{origin_team} -> {destination_team} penalty: {_format_timedelta(breakdown.penalty_duration)}"
        )
        print(
            f"{origin_team} -> {destination_team} taxi: {_format_timedelta(breakdown.taxi_duration)}"
        )
        print(
            f"{origin_team} -> {destination_team} TDP: {_format_timedelta(breakdown.tdp_duration)}"
        )
        print(
            f"{origin_team} -> {destination_team} ADP: {_format_timedelta(adp_duration)}"
        )
