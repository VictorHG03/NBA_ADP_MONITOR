from __future__ import annotations

import argparse
import csv
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from nba_adp_monitor.config import MonitorConfig, load_config
from nba_adp_monitor.travel import calculate_tdp_window_between_markets


MONTHS = (
    "october",
    "november",
    "december",
    "january",
    "february",
    "march",
    "april",
)

TEAM_ABBREVIATIONS = {
    "Atlanta Hawks": "ATL",
    "Boston Celtics": "BOS",
    "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI",
    "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL",
    "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW",
    "Houston Rockets": "HOU",
    "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC",
    "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN",
    "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK",
    "Oklahoma City Thunder": "OKC",
    "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX",
    "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC",
    "San Antonio Spurs": "SAS",
    "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA",
    "Washington Wizards": "WAS",
}

TEAM_MARKETS = {
    "ATL": ("Atlanta", "America/New_York"),
    "BOS": ("Boston", "America/New_York"),
    "BKN": ("Brooklyn", "America/New_York"),
    "CHA": ("Charlotte", "America/New_York"),
    "CHI": ("Chicago", "America/Chicago"),
    "CLE": ("Cleveland", "America/New_York"),
    "DAL": ("Dallas", "America/Chicago"),
    "DEN": ("Denver", "America/Denver"),
    "DET": ("Detroit", "America/New_York"),
    "GSW": ("San Francisco", "America/Los_Angeles"),
    "HOU": ("Houston", "America/Chicago"),
    "IND": ("Indianapolis", "America/Indiana/Indianapolis"),
    "LAC": ("Los Angeles", "America/Los_Angeles"),
    "LAL": ("Los Angeles", "America/Los_Angeles"),
    "MEM": ("Memphis", "America/Chicago"),
    "MIA": ("Miami", "America/New_York"),
    "MIL": ("Milwaukee", "America/Chicago"),
    "MIN": ("Minneapolis", "America/Chicago"),
    "NOP": ("New Orleans", "America/Chicago"),
    "NYK": ("New York", "America/New_York"),
    "OKC": ("Oklahoma City", "America/Chicago"),
    "ORL": ("Orlando", "America/New_York"),
    "PHI": ("Philadelphia", "America/New_York"),
    "PHX": ("Phoenix", "America/Phoenix"),
    "POR": ("Portland", "America/Los_Angeles"),
    "SAC": ("Sacramento", "America/Los_Angeles"),
    "SAS": ("San Antonio", "America/Chicago"),
    "TOR": ("Toronto", "America/Toronto"),
    "UTA": ("Salt Lake City", "America/Denver"),
    "WAS": ("Washington", "America/New_York"),
}

ARENA_MARKETS = {
    "Accor Arena": ("Paris", "Europe/Paris"),
    "Arena CDMX": ("Mexico City", "America/Mexico_City"),
    "T-Mobile Arena": ("Las Vegas", "America/Los_Angeles"),
}

CSV_FIELDS = (
    "team",
    "period_id",
    "period_type",
    "start_datetime",
    "end_datetime",
    "start_timezone",
    "end_timezone",
    "opponent",
    "home_away",
    "host_city",
    "origin_city",
    "destination_city",
    "notes",
)


class BasketballReferenceScheduleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, str]] = []
        self._row: dict[str, str] | None = None
        self._cell_key: str | None = None
        self._cell_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        if tag == "tr":
            self._row = {}
        elif self._row is not None and tag in {"td", "th"}:
            self._cell_key = attr_map.get("data-stat")
            self._cell_text = []

    def handle_data(self, data: str) -> None:
        if self._cell_key:
            self._cell_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._row is not None and self._cell_key:
            text = " ".join(" ".join(self._cell_text).split())
            self._row[self._cell_key] = text
            self._cell_key = None
            self._cell_text = []
        elif tag == "tr" and self._row is not None:
            if self._row.get("date_game") and self._row.get("visitor_team_name"):
                self.rows.append(self._row)
            self._row = None


@dataclass(frozen=True)
class SourceGame:
    date: datetime
    start_utc: datetime
    end_utc: datetime
    visitor: str
    visitor_name: str
    home: str
    home_name: str
    host_city: str
    host_timezone: str
    duration_minutes: int
    arena: str
    notes: str


def fetch_month(season_end_year: int, month: str) -> list[dict[str, str]]:
    url = f"https://www.basketball-reference.com/leagues/NBA_{season_end_year}_games-{month}.html"
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            html = response.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Could not fetch Basketball-Reference month '{month}': {exc}") from exc

    parser = BasketballReferenceScheduleParser()
    parser.feed(html)
    return parser.rows


def source_games(season_end_year: int, include_playoffs: bool) -> list[SourceGame]:
    games: list[SourceGame] = []
    regular_season_cutoff = datetime(season_end_year, 4, 30)
    if not include_playoffs:
        regular_season_cutoff = datetime(season_end_year, 4, 14)

    for index, month in enumerate(MONTHS):
        if index:
            time.sleep(1)
        for row in fetch_month(season_end_year, month):
            if row["date_game"] == "Date":
                continue
            game_date = parse_date(row["date_game"])
            if game_date >= regular_season_cutoff:
                continue
            if is_nba_cup_championship(row, game_date):
                continue
            visitor_name = row["visitor_team_name"]
            home_name = row["home_team_name"]
            if visitor_name not in TEAM_ABBREVIATIONS or home_name not in TEAM_ABBREVIATIONS:
                continue
            home = TEAM_ABBREVIATIONS[home_name]
            visitor = TEAM_ABBREVIATIONS[visitor_name]
            host_city, host_timezone = ARENA_MARKETS.get(
                row.get("arena_name", ""),
                TEAM_MARKETS[home],
            )
            duration_minutes = parse_duration(row.get("game_duration", ""))
            start_utc = parse_start_utc(game_date, row.get("game_start_time", ""))
            end_utc = start_utc + timedelta(minutes=duration_minutes)
            notes = row.get("game_remarks", "")
            if row.get("overtimes"):
                notes = f"{notes}; {row['overtimes']}".strip("; ")
            games.append(
                SourceGame(
                    date=game_date,
                    start_utc=start_utc,
                    end_utc=end_utc,
                    visitor=visitor,
                    visitor_name=visitor_name,
                    home=home,
                    home_name=home_name,
                    host_city=host_city,
                    host_timezone=host_timezone,
                    duration_minutes=duration_minutes,
                    arena=row.get("arena_name", ""),
                    notes=notes,
                )
            )
    return sorted(games, key=lambda game: (game.start_utc, game.home, game.visitor))


def is_nba_cup_championship(row: dict[str, str], game_date: datetime) -> bool:
    return (
        row.get("game_remarks") == "NBA Cup"
        and row.get("arena_name") == "T-Mobile Arena"
        and game_date.month == 12
        and game_date.day >= 16
    )


def parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%a, %b %d, %Y")


def parse_start_utc(game_date: datetime, value: str) -> datetime:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})p", value)
    if not match:
        raise ValueError(f"Unsupported Basketball-Reference start time: {value!r}")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour != 12:
        hour += 12
    eastern = ZoneInfo("America/New_York")
    return game_date.replace(hour=hour, minute=minute, tzinfo=eastern).astimezone(UTC)


def parse_duration(value: str) -> int:
    match = re.fullmatch(r"(\d+):(\d{2})", value.strip())
    if not match:
        return 150
    return int(match.group(1)) * 60 + int(match.group(2))


def build_team_rows(
    games: Iterable[SourceGame],
    config: MonitorConfig,
) -> dict[str, list[dict[str, str]]]:
    rows_by_team = {team: [] for team in sorted(TEAM_MARKETS)}
    games_by_team = {team: [] for team in sorted(TEAM_MARKETS)}
    for game in games:
        games_by_team[game.home].append(game)
        games_by_team[game.visitor].append(game)

    for team, team_games in games_by_team.items():
        current_city, current_timezone = TEAM_MARKETS[team]
        for game in sorted(team_games, key=lambda item: item.start_utc):
            if current_city != game.host_city:
                rows_by_team[team].append(
                    travel_row(
                        team=team,
                        origin_city=current_city,
                        origin_timezone=current_timezone,
                        destination_city=game.host_city,
                        destination_timezone=game.host_timezone,
                        next_event_start_utc=game.start_utc,
                        previous_event_end_utc=previous_event_end_utc(rows_by_team[team]),
                        next_opponent=game.home if team == game.visitor else game.visitor,
                        config=config,
                    )
                )
            rows_by_team[team].append(game_row(team, game))
            current_city = game.host_city
            current_timezone = game.host_timezone

        rows_by_team[team] = assign_period_ids(team, rows_by_team[team])

    return rows_by_team


def previous_event_end_utc(rows: list[dict[str, str]]) -> datetime | None:
    if not rows:
        return None
    timezone = ZoneInfo(rows[-1]["end_timezone"])
    local_end = datetime.fromisoformat(rows[-1]["end_datetime"]).replace(tzinfo=timezone)
    return local_end.astimezone(UTC)


def travel_row(
    *,
    team: str,
    origin_city: str,
    origin_timezone: str,
    destination_city: str,
    destination_timezone: str,
    next_event_start_utc: datetime,
    previous_event_end_utc: datetime | None,
    next_opponent: str,
    config: MonitorConfig,
) -> dict[str, str]:
    start_utc, end_utc = calculate_tdp_window_between_markets(
        origin_city,
        destination_city,
        previous_event_end_utc=previous_event_end_utc,
        next_event_start_utc=next_event_start_utc,
        target_arrival_before_event_minutes=(
            config.travel.target_arrival_before_event_minutes
        ),
        earth_radius_miles=config.travel.earth_radius_miles,
        cruise_speed_mph=config.travel.cruise_speed_mph,
        flight_operational_buffer_minutes=(
            config.travel.flight_operational_buffer_minutes
        ),
    )

    start_local = start_utc.astimezone(ZoneInfo(origin_timezone))
    end_local = end_utc.astimezone(ZoneInfo(destination_timezone))
    return {
        "team": team,
        "period_id": "",
        "period_type": "TDP",
        "start_datetime": format_local(start_local),
        "end_datetime": format_local(end_local),
        "start_timezone": origin_timezone,
        "end_timezone": destination_timezone,
        "opponent": "",
        "home_away": "",
        "host_city": "",
        "origin_city": origin_city,
        "destination_city": destination_city,
        "notes": (
            "inferred travel from Basketball-Reference schedule before game "
            f"vs {next_opponent}"
        ),
    }


def game_row(team: str, game: SourceGame) -> dict[str, str]:
    is_home = team == game.home
    opponent = game.visitor if is_home else game.home
    start_local = game.start_utc.astimezone(ZoneInfo(game.host_timezone))
    end_local = game.end_utc.astimezone(ZoneInfo(game.host_timezone))
    notes = (
        "Basketball-Reference schedule"
        f"; LOG={game.duration_minutes // 60}:{game.duration_minutes % 60:02d}"
        f"; arena={game.arena}"
    )
    if game.notes:
        notes = f"{notes}; notes={game.notes}"
    return {
        "team": team,
        "period_id": "",
        "period_type": "GDP",
        "start_datetime": format_local(start_local),
        "end_datetime": format_local(end_local),
        "start_timezone": game.host_timezone,
        "end_timezone": game.host_timezone,
        "opponent": opponent,
        "home_away": "HOME" if is_home else "AWAY",
        "host_city": game.host_city,
        "origin_city": "",
        "destination_city": "",
        "notes": notes,
    }


def format_local(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M")


def assign_period_ids(team: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    ordered = sorted(
        rows,
        key=lambda row: (
            datetime.fromisoformat(row["start_datetime"]).replace(
                tzinfo=ZoneInfo(row["start_timezone"])
            ).astimezone(UTC),
            row["period_type"],
            row.get("opponent", ""),
        ),
    )
    for index, row in enumerate(ordered, start=1):
        row["period_id"] = f"{team}_{index:03d}"
    return ordered


def write_team_csvs(rows_by_team: dict[str, list[dict[str, str]]], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for team, rows in rows_by_team.items():
        path = output_dir / f"{team}.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def validate_regular_season_shape(rows_by_team: dict[str, list[dict[str, str]]]) -> None:
    bad_counts = {
        team: sum(1 for row in rows if row["period_type"] == "GDP")
        for team, rows in rows_by_team.items()
        if sum(1 for row in rows if row["period_type"] == "GDP") != 82
    }
    if bad_counts:
        formatted = ", ".join(f"{team}={count}" for team, count in sorted(bad_counts.items()))
        raise RuntimeError(f"Expected every team to have 82 GDP rows; got {formatted}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import NBA schedule CSVs from Basketball-Reference monthly schedule pages."
    )
    parser.add_argument("--season-end-year", type=int, default=2025)
    parser.add_argument("--out", type=Path, default=Path("data/teams"))
    parser.add_argument("--rules", type=Path, default=Path("config/rules.yaml"))
    parser.add_argument("--include-playoffs", action="store_true")
    args = parser.parse_args()

    config = load_config(args.rules)
    games = source_games(args.season_end_year, include_playoffs=args.include_playoffs)
    rows_by_team = build_team_rows(games, config)
    if not args.include_playoffs:
        validate_regular_season_shape(rows_by_team)
    write_team_csvs(rows_by_team, args.out)

    gdp_count = sum(
        1 for rows in rows_by_team.values() for row in rows if row["period_type"] == "GDP"
    )
    tdp_count = sum(
        1 for rows in rows_by_team.values() for row in rows if row["period_type"] == "TDP"
    )
    print(
        f"Wrote {len(rows_by_team)} team files to {args.out} "
        f"({gdp_count} GDP, {tdp_count} inferred TDP)."
    )


if __name__ == "__main__":
    main()
