from __future__ import annotations

from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable

import pandas as pd
import streamlit as st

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
from nba_adp_monitor.config import ConfigError, load_config
from nba_adp_monitor.frontend import (
    buffer_rows,
    gdp_finish_time_distribution_rows,
    gdp_finish_time_rows,
    home_away_game_rows,
    period_rows,
    period_rows_for_evaluation,
    rule_rows,
    summarize_evaluation,
    summarize_periods,
    team_free_day_rows,
    team_free_day_streak_rows,
    team_mileage_rows,
    team_tdp_summary_rows,
    travel_rows,
)
from nba_adp_monitor.ingest import IngestError, load_team_directory
from nba_adp_monitor.rest import (
    SEVERITY_ORDER,
    adp_consecutive_day_rows,
    build_rest_intervals,
    calendar_stress_rows,
    rest_interval_rows,
    summarize_rest,
    team_season_rest_rows,
    team_rest_rows,
)
from nba_adp_monitor.rules import evaluate_rules
from nba_adp_monitor.validators import validate_calendar

ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = ROOT / "data" / "teams"
DEFAULT_RULES_PATH = ROOT / "config" / "rules.yaml"
EVALUATION_STATUS_OPTIONS = {
    "Violation": "affected",
    "Related": "related",
    "Clear": "clear",
}


st.set_page_config(
    page_title="NBA ADP Monitor",
    layout="wide",
)


def main() -> None:
    _inject_styles()

    _render_header()

    with st.sidebar:
        st.header("Data load")
        use_sample_data = st.toggle("Use sample CSVs", value=True)
        uploaded_csvs = st.file_uploader(
            "Team CSVs",
            type=["csv"],
            accept_multiple_files=True,
        )
        uploaded_rules = st.file_uploader("Rules YAML", type=["yaml", "yml"])
        st.divider()
        st.caption("CSV")
        st.info(_source_label(uploaded_csvs, use_sample_data))
        st.caption("Rules")
        st.info(uploaded_rules.name if uploaded_rules else DEFAULT_RULES_PATH.name)

    try:
        with TemporaryDirectory() as temp_dir:
            rules_path = _rules_path(uploaded_rules, Path(temp_dir))
            config = load_config(rules_path)
            data_dir = _data_dir(uploaded_csvs, use_sample_data, Path(temp_dir))

            if data_dir is None:
                _render_empty_state()
                return

            periods = load_team_directory(data_dir, config)
            flags = validate_calendar(periods)
            flags.extend(evaluate_rules(periods, config))
    except (ConfigError, IngestError) as exc:
        st.error(str(exc))
        return

    _render_dashboard(
        periods,
        flags,
        config,
        csv_source=_source_label(uploaded_csvs, use_sample_data),
        rules_source=uploaded_rules.name if uploaded_rules else DEFAULT_RULES_PATH.name,
    )


def _render_header() -> None:
    st.markdown(
        """
        <section class="app-hero">
            <div>
                <p class="eyebrow">NBA ADP Monitor</p>
                <h1>Schedule evaluation</h1>
                <p>Team CSVs, loaded rules, evaluation flags, and timeline context in one view.</p>
            </div>
            <span class="hero-pill">Evaluation active</span>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_dashboard(
    periods, flags, config, csv_source: str, rules_source: str
) -> None:
    team_options = ["Global"] + sorted({period.team for period in periods})
    selected_summary_scope = st.selectbox("Summary scope", team_options, index=0)
    scoped_periods = _filter_periods_for_scope(periods, selected_summary_scope)
    scoped_flags = _filter_flags_for_scope(flags, selected_summary_scope)
    rows = period_rows(scoped_periods)
    summary = summarize_periods(scoped_periods)
    evaluation_summary = summarize_evaluation(scoped_flags, scoped_periods)

    metric_columns = st.columns(5)
    metrics = [
        ("Periods", summary["period_count"], "loaded rows"),
        ("Teams", summary["team_count"], "in scope"),
        ("Active rules", _enabled_rule_count(config), "configured"),
        ("Flags", evaluation_summary["flag_count"], "violations"),
        ("Affected periods", evaluation_summary["affected_period_count"], "with flags"),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail)

    secondary_columns = st.columns(5)
    secondary_metrics = [
        ("GDP", summary["gdp_count"], "game duty periods"),
        ("TDP", summary["tdp_count"], "travel duty periods"),
        ("Average ADP", summary["average_adp_hhmmss"], "per period"),
        ("Violated rules", evaluation_summary["rule_count"], "with flags"),
        ("Affected teams", evaluation_summary["affected_team_count"], "with flags"),
    ]
    for column, (label, value, detail) in zip(secondary_columns, secondary_metrics):
        with column:
            _metric_card(label, value, detail, compact=True)

    st.markdown(
        f"""
        <div class="status-strip">
            <div>
                <span>Loaded window</span>
                <strong>{summary["start_date"]} to {summary["end_date"]}</strong>
            </div>
            <div>
                <span>CSVs</span>
                <strong>{escape(csv_source)}</strong>
            </div>
            <div>
                <span>Rules</span>
                <strong>{escape(rules_source)}</strong>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    (
        periods_tab,
        travel_tab,
        analytics_tab,
        evaluation_tab,
        rest_tab,
        rules_tab,
        buffers_tab,
    ) = st.tabs(
        [
            "Loaded periods",
            "Computed TDP",
            "Season charts",
            "Evaluation",
            "Rest",
            "Rules",
            "Buffers",
        ]
    )

    with periods_tab:
        st.subheader("Loaded periods")
        st.dataframe(
            rows,
            width="stretch",
            hide_index=True,
            column_order=[
                "team",
                "type",
                "period_id",
                "start",
                "end",
                "adp",
                "pre_buffer_hhmmss",
                "post_buffer_hhmmss",
                "opponent",
                "home_away",
                "host_city",
                "origin_city",
                "destination_city",
                "source",
            ],
            column_config={
                "period_id": "Period",
                "adp": "ADP",
                "pre_buffer_hhmmss": "Pre-buffer",
                "post_buffer_hhmmss": "Post-buffer",
                "home_away": "Home/away",
                "host_city": "Host city",
                "origin_city": "Origin",
                "destination_city": "Destination",
            },
        )

    with travel_tab:
        _render_travel_dashboard(scoped_periods)

    with analytics_tab:
        _render_season_charts(scoped_periods)

    with evaluation_tab:
        _render_evaluation(scoped_periods, scoped_flags, evaluation_summary)

    with rest_tab:
        _render_rest_dashboard(scoped_periods)

    with rules_tab:
        rules = rule_rows(config)
        enabled_count = sum(1 for row in rules if row["status"] == "enabled")
        _metric_card("Active rules", f"{enabled_count}/{len(rules)}", "configured")
        st.dataframe(
            rules,
            width="stretch",
            hide_index=True,
            column_config={
                "rule": "Rule",
                "status": "Status",
                "parameters": "Parameters",
            },
        )

    with buffers_tab:
        st.subheader("Applied buffers")
        st.dataframe(
            _buffer_rows_for_scope(config, selected_summary_scope),
            width="stretch",
            hide_index=True,
            column_order=["scope", "team", "period_type", "pre", "post"],
            column_config={
                "scope": "Scope",
                "team": "Team",
                "period_type": "Type",
                "pre": "Pre-buffer",
                "post": "Post-buffer",
            },
        )


def _rules_path(uploaded_rules, temp_dir: Path) -> Path:
    if uploaded_rules is None:
        return DEFAULT_RULES_PATH
    path = temp_dir / "rules.yaml"
    path.write_bytes(uploaded_rules.getbuffer())
    return path


def _data_dir(
    uploaded_csvs: Iterable | None, use_sample_data: bool, temp_dir: Path
) -> Path | None:
    uploads = list(uploaded_csvs or [])
    if uploads:
        data_dir = temp_dir / "teams"
        data_dir.mkdir()
        for index, upload in enumerate(uploads, start=1):
            filename = Path(upload.name).name or f"team_{index}.csv"
            destination = data_dir / filename
            if destination.exists():
                destination = data_dir / f"{index}_{filename}"
            destination.write_bytes(upload.getbuffer())
        return data_dir

    if use_sample_data:
        return DEFAULT_DATA_DIR

    return None


def _source_label(uploaded_csvs: Iterable | None, use_sample_data: bool) -> str:
    uploads = list(uploaded_csvs or [])
    if uploads:
        return f"{len(uploads)} uploaded file(s)"
    if use_sample_data:
        return str(DEFAULT_DATA_DIR.relative_to(ROOT))
    return "No CSVs"


def _render_empty_state() -> None:
    st.info("Upload one or more CSVs, or enable the sample CSVs.")


def _render_travel_dashboard(periods) -> None:
    st.subheader("Computed TDP")

    rows = travel_rows(periods)
    if not rows:
        st.info("No hay TDP en el alcance actual.")
        return

    tdp_count = len(rows)
    average_flight_minutes = round(
        sum(row["flight_minutes"] for row in rows) / tdp_count
    )
    average_tdp_minutes = round(sum(row["tdp_minutes"] for row in rows) / tdp_count)
    average_adp_minutes = round(sum(row["adp_minutes"] for row in rows) / tdp_count)

    metric_columns = st.columns(4)
    metrics = [
        ("TDP routes", tdp_count, "calculated from travel.py"),
        ("Average flight", _minutes_to_hhmmss(average_flight_minutes), "flight only"),
        (
            "Average TDP",
            _minutes_to_hhmmss(average_tdp_minutes),
            "flight + taxi + penalty",
        ),
        (
            "Average ADP",
            _minutes_to_hhmmss(average_adp_minutes),
            "TDP + pre/post buffers",
        ),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)

    st.dataframe(
        rows,
        width="stretch",
        hide_index=True,
        column_order=[
            "team",
            "period_id",
            "origin_city",
            "destination_city",
            "distance_miles",
            "flight",
            "penalty",
            "taxi",
            "tdp",
            "pre_buffer",
            "post_buffer",
            "adp",
            "start",
            "end",
            "source",
        ],
        column_config={
            "period_id": "Period",
            "origin_city": "Origin",
            "destination_city": "Destination",
            "distance_miles": "Distance (mi)",
            "flight": "Flight",
            "penalty": "Penalty",
            "taxi": "Taxi",
            "tdp": "TDP",
            "adp": "ADP",
            "pre_buffer": "Pre-buffer (min)",
            "post_buffer": "Post-buffer (min)",
            "start": "Start",
            "end": "End",
        },
    )


def _render_season_charts(periods) -> None:
    st.subheader("Season charts")

    if not periods:
        st.info("No duty periods in the current scope.")
        return

    intervals = build_rest_intervals(periods)
    season_rest_df = pd.DataFrame(team_season_rest_rows(intervals))
    tdp_df = pd.DataFrame(team_tdp_summary_rows(periods))
    free_days_df = pd.DataFrame(team_free_day_rows(periods))
    finish_time_df = pd.DataFrame(gdp_finish_time_rows(periods))
    finish_distribution_df = pd.DataFrame(gdp_finish_time_distribution_rows(periods))
    adp_streak_df = pd.DataFrame(adp_consecutive_day_rows(periods))
    free_streak_df = pd.DataFrame(team_free_day_streak_rows(periods))
    home_away_df = pd.DataFrame(home_away_game_rows(periods))

    first_row = st.columns(2)
    with first_row[0]:
        st.markdown("#### Average total season rest per team")
        st.altair_chart(team_average_rest_chart(season_rest_df), width="stretch")
    with first_row[1]:
        st.markdown("#### Average TDP per team")
        st.altair_chart(team_average_tdp_chart(tdp_df), width="stretch")

    second_row = st.columns(2)
    with second_row[0]:
        st.markdown("#### Number of TDP per team")
        st.altair_chart(team_tdp_count_chart(tdp_df), width="stretch")
    with second_row[1]:
        st.markdown("#### Total free days per team")
        st.altair_chart(team_free_days_chart(free_days_df), width="stretch")

    third_row = st.columns(2)
    with third_row[0]:
        st.markdown("#### Repeated late GDP finish time")
        st.altair_chart(
            gdp_finish_time_heatmap(finish_distribution_df),
            width="stretch",
        )
    with third_row[1]:
        st.markdown("#### Maximum consecutive days with ADP")
        st.altair_chart(max_consecutive_adp_chart(adp_streak_df), width="stretch")

    st.markdown("#### Maximum consecutive free days")
    st.altair_chart(
        max_consecutive_free_days_chart(free_streak_df),
        width="stretch",
    )

    st.markdown("#### Season mileage by team")
    mileage_df = pd.DataFrame(team_mileage_rows(periods))
    st.dataframe(
        mileage_df,
        width="stretch",
        hide_index=True,
        column_order=["team", "total_miles", "avg_miles", "route_count"],
        column_config={
            "team": "Team",
            "total_miles": "Total miles",
            "avg_miles": "Avg miles / route",
            "route_count": "Routes",
        },
    )

    st.markdown("#### Number of games: home vs away")
    st.altair_chart(home_away_games_chart(home_away_df), width="stretch")

    table_columns = st.columns(2)
    with table_columns[0]:
        st.markdown("#### TDP and free-day detail")
        team_summary = _merge_team_summary_frames(tdp_df, free_days_df)
        _render_rest_dataframe(
            team_summary,
            [
                "team",
                "tdp_count",
                "average_tdp",
                "total_tdp",
                "free_day_count",
                "free_day_share",
                "adp_day_count",
                "season_days",
            ],
        )
    with table_columns[1]:
        st.markdown("#### GDP finish and ADP streak detail")
        finish_streak_summary = _merge_team_summary_frames(
            finish_time_df,
            adp_streak_df,
        )
        _render_rest_dataframe(
            finish_streak_summary,
            [
                "team",
                "finish_time",
                "finish_count",
                "finish_share",
                "consecutive_days",
                "start_date",
                "end_date",
            ],
        )


def _merge_team_summary_frames(
    left: pd.DataFrame, right: pd.DataFrame
) -> pd.DataFrame:
    if left.empty:
        return right
    if right.empty:
        return left
    return left.merge(right, on="team", how="outer")


def _minutes_to_hhmmss(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours:02d}:{remainder:02d}:00"


def _render_rest_dashboard(periods) -> None:
    st.subheader("Rest dashboard")

    intervals = build_rest_intervals(periods)
    if not intervals:
        st.info("At least two duty periods for the same team are required.")
        return

    transition_options = sorted({interval.transition_type for interval in intervals})
    severity_options = [
        severity
        for severity in SEVERITY_ORDER
        if any(interval.severity == severity for interval in intervals)
    ]

    filter_columns = st.columns([1, 1, 2])
    with filter_columns[0]:
        selected_transitions = st.multiselect(
            "Transition",
            transition_options,
            default=transition_options,
        )
    with filter_columns[1]:
        selected_severities = st.multiselect(
            "Severity",
            severity_options,
            default=severity_options,
            format_func=_rest_severity_label,
        )

    filtered_intervals = [
        interval
        for interval in intervals
        if interval.transition_type in selected_transitions
        and interval.severity in selected_severities
    ]
    filtered_rows = rest_interval_rows(filtered_intervals)
    summary = summarize_rest(filtered_intervals)

    _render_rest_legend()
    _render_rest_metrics(summary)

    if not filtered_rows:
        st.info("No rest intervals match the current filters.")
        return

    rest_df = pd.DataFrame(filtered_rows)
    _render_rest_charts(rest_df)
    _render_rest_tables(filtered_intervals, rest_df)


def _render_rest_legend() -> None:
    badges = "".join(
        (
            f'<span class="rest-badge rest-badge--{escape(severity)}">'
            f"{escape(_rest_severity_label(severity))}</span>"
        )
        for severity in SEVERITY_ORDER
    )
    st.markdown(f'<div class="rest-legend">{badges}</div>', unsafe_allow_html=True)


def _render_rest_metrics(summary: dict) -> None:
    metric_columns = st.columns(5)
    metrics = [
        ("Median rest", summary["median_rest_hhmmss"], "effective intervals"),
        ("Min rest", summary["min_non_overlap_hhmmss"], "non-overlap"),
        ("<10h", summary["under_10h_count"], "short rest"),
        ("<12h", summary["under_12h_count"], "below threshold"),
        ("Overlaps", summary["overlap_count"], "effective windows"),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)


def _render_rest_charts(rest_df: pd.DataFrame) -> None:
    first_row = st.columns(2)
    with first_row[0]:
        st.markdown("#### Rest distribution")
        st.altair_chart(rest_distribution_chart(rest_df), width="stretch")
    with first_row[1]:
        st.markdown("#### Team risk")
        st.altair_chart(team_rest_risk_chart(rest_df), width="stretch")

    second_row = st.columns(2)
    with second_row[0]:
        st.markdown("#### Travel before game")
        st.altair_chart(travel_to_game_chart(rest_df), width="stretch")
    with second_row[1]:
        st.markdown("#### Monthly rest")
        st.altair_chart(monthly_rest_heatmap(rest_df), width="stretch")


def _render_rest_tables(intervals, rest_df: pd.DataFrame) -> None:
    st.markdown("#### Worst rest intervals")
    worst = rest_df.sort_values(["rest_minutes", "team", "current_date"]).head(30)
    _render_rest_dataframe(
        worst,
        [
            "team",
            "current_date",
            "transition_type",
            "severity",
            "rest_hhmmss",
            "rest_hours",
            "previous_period_id",
            "current_period_id",
            "opponent",
            "home_away",
            "host_city",
            "origin_city",
            "destination_city",
        ],
    )

    _render_travel_before_game_table(intervals, rest_df)
    _render_travel_after_game_table(intervals, rest_df)

    table_columns = st.columns(2)
    with table_columns[0]:
        st.markdown("#### Team comparison")
        team_rows = pd.DataFrame(team_rest_rows(intervals))
        _render_rest_dataframe(
            team_rows,
            [
                "team",
                "interval_count",
                "median_rest",
                "p10_rest",
                "under_10h_count",
                "under_12h_count",
                "overlap_count",
                "travel_to_game_under_12h_count",
            ],
        )
    with table_columns[1]:
        st.markdown("#### Calendar stress windows")
        stress_rows = pd.DataFrame(calendar_stress_rows(intervals)).head(30)
        _render_rest_dataframe(
            stress_rows,
            [
                "team",
                "month",
                "interval_count",
                "p10_rest",
                "under_10h_count",
                "under_12h_count",
                "overlap_count",
            ],
        )


def _render_travel_before_game_table(intervals, rest_df: pd.DataFrame) -> None:
    travel_intervals = [
        interval for interval in intervals if interval.is_travel_to_game
    ]
    travel_df = rest_df[rest_df["transition_type"] == "TDP->GDP"].copy()

    st.markdown("#### Travel before game detail")
    if travel_df.empty:
        st.info("No travel-to-game intervals match the current filters.")
        return

    travel_summary = summarize_rest(travel_intervals)
    metric_columns = st.columns(4)
    metrics = [
        ("TDP -> GDP", travel_summary["interval_count"], "travel before game"),
        ("<12h", travel_summary["travel_to_game_under_12h_count"], "below threshold"),
        ("Worst rest", travel_summary["min_rest_hhmmss"], "effective interval"),
        (
            "Most exposed",
            travel_summary["worst_team"] or "N/A",
            f"{travel_summary['worst_team_under_12h_count']} intervals",
        ),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)

    _render_rest_dataframe(
        travel_df.sort_values(["rest_minutes", "team", "current_date"]).head(30),
        [
            "team",
            "current_date",
            "severity",
            "rest_hhmmss",
            "rest_hours",
            "previous_period_id",
            "current_period_id",
            "opponent",
            "home_away",
            "host_city",
            "origin_city",
            "destination_city",
        ],
    )


def _render_travel_after_game_table(intervals, rest_df: pd.DataFrame) -> None:
    travel_intervals = [
        interval for interval in intervals if interval.transition_type == "GDP->TDP"
    ]
    travel_df = rest_df[rest_df["transition_type"] == "GDP->TDP"].copy()

    st.markdown("#### Travel after game detail")
    if travel_df.empty:
        st.info("No game-to-travel intervals match the current filters.")
        return

    travel_summary = summarize_rest(travel_intervals)
    metric_columns = st.columns(4)
    metrics = [
        ("GDP -> TDP", travel_summary["interval_count"], "travel after game"),
        ("<12h", travel_summary["under_12h_count"], "before travel"),
        ("Worst rest", travel_summary["min_rest_hhmmss"], "effective interval"),
        (
            "Most exposed",
            travel_summary["worst_team"] or "N/A",
            f"{travel_summary['worst_team_under_12h_count']} intervals",
        ),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)

    _render_rest_dataframe(
        travel_df.sort_values(["rest_minutes", "team", "current_date"]).head(30),
        [
            "team",
            "current_date",
            "severity",
            "rest_hhmmss",
            "rest_hours",
            "previous_period_id",
            "current_period_id",
            "opponent",
            "home_away",
            "host_city",
            "origin_city",
            "destination_city",
        ],
    )


def _render_rest_dataframe(frame: pd.DataFrame, column_order: list[str]) -> None:
    if frame.empty:
        st.info("No rows to display.")
        return

    st.dataframe(
        frame,
        width="stretch",
        hide_index=True,
        column_order=[column for column in column_order if column in frame.columns],
        column_config={
            "team": "Team",
            "current_date": "Date",
            "current_month": "Month",
            "month": "Month",
            "transition_type": "Transition",
            "severity": "Severity",
            "rest_hhmmss": "Rest",
            "rest_hours": st.column_config.NumberColumn("Rest hours", format="%.1f"),
            "previous_period_id": "Previous period",
            "current_period_id": "Current period",
            "opponent": "Opponent",
            "home_away": "Home/away",
            "host_city": "Host city",
            "origin_city": "Origin",
            "destination_city": "Destination",
            "interval_count": "Intervals",
            "median_rest": "Median rest",
            "p10_rest": "P10 rest",
            "under_10h_count": "<10h",
            "under_12h_count": "<12h",
            "overlap_count": "Overlaps",
            "travel_to_game_under_12h_count": "Travel <12h",
            "tdp_count": "TDP",
            "average_tdp": "Average TDP",
            "total_tdp": "Total TDP",
            "free_day_count": "Free days",
            "free_day_share": st.column_config.NumberColumn(
                "Free days %",
                format="%.1f%%",
            ),
            "adp_day_count": "ADP days",
            "season_days": "Season days",
            "finish_time": "GDP finish time",
            "finish_count": "Repeated games",
            "finish_share": st.column_config.NumberColumn(
                "Mode share",
                format="%.1f%%",
            ),
            "consecutive_days": "ADP days",
            "start_date": "Start",
            "end_date": "End",
        },
    )


def _rest_severity_label(severity: str) -> str:
    labels = {
        "overlap": "Overlap",
        "under_10h": "Under 10h",
        "under_12h": "Under 12h",
        "normal": "Normal",
    }
    return labels.get(severity, severity)


def _filter_periods_for_scope(periods, selected_scope: str):
    if selected_scope == "Global":
        return periods
    return [period for period in periods if period.team == selected_scope]


def _filter_flags_for_scope(flags, selected_scope: str):
    if selected_scope == "Global":
        return flags
    return [flag for flag in flags if flag.team == selected_scope]


def _buffer_rows_for_scope(config, _selected_scope: str) -> list[dict]:
    return buffer_rows(config)


def _render_evaluation(periods, flags, evaluation_summary: dict) -> None:
    st.subheader("Evaluation report")

    metric_columns = st.columns(4)
    metrics = [
        ("Flags", evaluation_summary["flag_count"], "violations"),
        ("Violated rules", evaluation_summary["rule_count"], "codes with flags"),
        ("Affected teams", evaluation_summary["affected_team_count"], "teams"),
        ("Affected periods", evaluation_summary["affected_period_count"], "periods"),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)

    if not flags:
        st.markdown(
            """
            <div class="success-box">
                No flags. Loaded periods pass the current validations.
            </div>
            """,
            unsafe_allow_html=True,
        )
        _render_period_timeline(period_rows_for_evaluation(periods, flags))
        return

    st.markdown("#### Timeline filters")
    rule_options = sorted({flag.code for flag in flags})
    team_options = sorted({period.team for period in periods})
    filter_columns = st.columns([1.4, 1.2, 1.1])
    with filter_columns[0]:
        selected_rule_codes = st.multiselect(
            "Rule codes",
            rule_options,
            placeholder="All rules",
            help="Select one or more rule codes to show only those violations in the cards.",
        )
    with filter_columns[1]:
        selected_teams = st.multiselect(
            "Teams",
            team_options,
            placeholder="All teams",
            help="Limit the period cards to selected teams.",
        )
    with filter_columns[2]:
        selected_status_labels = st.multiselect(
            "Card status",
            list(EVALUATION_STATUS_OPTIONS),
            default=["Violation", "Related"],
            help="Choose whether to show violating, related, or clear period cards.",
        )

    selected_statuses = {
        EVALUATION_STATUS_OPTIONS[label] for label in selected_status_labels
    }
    timeline_rows = period_rows_for_evaluation(
        periods,
        flags,
        selected_codes=selected_rule_codes,
    )
    timeline_rows = _filter_evaluation_rows(
        timeline_rows,
        selected_teams=selected_teams,
        selected_statuses=selected_statuses,
    )
    _render_evaluation_filter_summary(timeline_rows)

    if not timeline_rows:
        st.info("No period cards match the current evaluation filters.")
        return

    _render_period_timeline(timeline_rows, title="Filtered timeline")


def _filter_evaluation_rows(
    rows: list[dict],
    *,
    selected_teams: Iterable[str],
    selected_statuses: set[str],
) -> list[dict]:
    return [
        row
        for row in rows
        if (not selected_teams or row["team"] in selected_teams)
        and row["evaluation_status"] in selected_statuses
    ]


def _render_evaluation_filter_summary(rows: list[dict]) -> None:
    metric_columns = st.columns(4)
    metrics = [
        ("Shown cards", len(rows), "period cards"),
        (
            "Violation cards",
            sum(1 for row in rows if row["evaluation_status"] == "affected"),
            "with selected rule flags",
        ),
        (
            "Related cards",
            sum(1 for row in rows if row["evaluation_status"] == "related"),
            "context periods",
        ),
        ("Teams shown", len({row["team"] for row in rows}), "in filtered cards"),
    ]
    for column, (label, value, detail) in zip(metric_columns, metrics):
        with column:
            _metric_card(label, value, detail, compact=True)


def _render_period_timeline(rows: list[dict], title: str = "Global timeline") -> None:
    st.markdown(f"#### {title}")
    by_team: dict[str, list[dict]] = {}
    for row in rows:
        by_team.setdefault(row["team"], []).append(row)

    for team, team_rows in sorted(by_team.items()):
        cards = "".join(_period_card(row) for row in team_rows)
        st.html(
            (
                '<section class="team-timeline">'
                f"<h4>{escape(team)}</h4>"
                f'<div class="period-grid">{cards}</div>'
                "</section>"
            )
        )


def _period_card(row: dict) -> str:
    status = row["evaluation_status"]
    opponent = (
        row.get("opponent") or row.get("host_city") or row.get("destination_city") or ""
    )
    flag_details = _period_flag_details(row)
    return (
        f'<article class="period-card period-card--{escape(status)}">'
        '<div class="period-card__top">'
        f"<strong>{escape(row['period_id'])}</strong>"
        f"{_period_badges(row)}"
        "</div>"
        f"<p>{escape(row['type'])} - {escape(row['start'])} to {escape(row['end'])}</p>"
        f"<small>ADP {escape(str(row['adp']))}{_optional_context(opponent)}</small>"
        f"{flag_details}"
        "</article>"
    )


def _period_badges(row: dict) -> str:
    badges = [
        f'<span class="period-badge period-badge--type">{escape(row["type"])}</span>'
    ]
    if row.get("affected_flags"):
        badges.append(
            '<span class="period-badge period-badge--affected">Violation</span>'
        )
    if row.get("related_flags"):
        badges.append('<span class="period-badge period-badge--related">Related</span>')
    if not row.get("affected_flags") and not row.get("related_flags"):
        badges.append('<span class="period-badge period-badge--clear">Clear</span>')
    return f'<div class="period-card__badges">{"".join(badges)}</div>'


def _period_flag_details(row: dict) -> str:
    affected = "".join(
        _timeline_flag_item(flag, "Violates") for flag in row.get("affected_flags", [])
    )
    related = "".join(
        _timeline_flag_item(flag, "Related to") for flag in row.get("related_flags", [])
    )
    if not affected and not related:
        return ""
    return f'<div class="timeline-flags">{affected}{related}</div>'


def _timeline_flag_item(flag: dict, label: str) -> str:
    metadata = flag.get("metadata") or "No metadata"
    related = flag.get("related_periods") or "None"
    affected_period = flag.get("affected_period") or ""
    return (
        f'<div class="timeline-flag timeline-flag--{escape(flag["role"])}">'
        f"<strong>{escape(label)} {escape(flag['rule_code'])}</strong>"
        f"<span>affected={escape(affected_period)} | related={escape(related)}</span>"
        f"<small>{escape(metadata)}</small>"
        "</div>"
    )


def _optional_context(value: str) -> str:
    if not value:
        return ""
    return f" - {escape(value)}"


def _metric_card(label: str, value: object, detail: str, compact: bool = False) -> None:
    compact_class = " metric-card--compact" if compact else ""
    st.markdown(
        f"""
        <div class="metric-card{compact_class}">
            <span>{escape(label)}</span>
            <strong>{escape(str(value))}</strong>
            <small>{escape(detail)}</small>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _enabled_rule_count(config) -> str:
    enabled = sum(1 for rule in config.rules.values() if rule.enabled)
    return f"{enabled}/{len(config.rules)}"


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
            :root {
                color-scheme: light;
            }

            .stApp {
                background: #f6f8fb;
            }

            .block-container {
                max-width: 1480px;
                padding-top: 2rem;
                padding-bottom: 3rem;
            }

            .app-hero {
                align-items: flex-start;
                background: #172033;
                border-radius: 8px;
                color: #ffffff;
                display: flex;
                justify-content: space-between;
                margin-bottom: 1.25rem;
                padding: 1.5rem;
            }

            .app-hero h1 {
                color: #ffffff;
                font-size: 2.25rem;
                letter-spacing: 0;
                line-height: 1.1;
                margin: 0;
            }

            .app-hero p {
                color: #dbeafe;
                margin: 0.45rem 0 0;
            }

            .eyebrow {
                color: #7dd3fc !important;
                font-size: 0.78rem;
                font-weight: 750;
                letter-spacing: 0.08em;
                margin: 0 0 0.45rem !important;
                text-transform: uppercase;
            }

            .hero-pill {
                background: #ecfdf5;
                border: 1px solid #a7f3d0;
                border-radius: 999px;
                color: #065f46;
                font-size: 0.85rem;
                font-weight: 700;
                padding: 0.45rem 0.75rem;
                white-space: nowrap;
            }

            .metric-card {
                background: #ffffff;
                border: 1px solid #d9e2ec;
                border-radius: 8px;
                box-shadow: 0 10px 24px rgba(24, 33, 47, 0.08);
                min-height: 118px;
                padding: 1rem;
            }

            .metric-card span,
            .status-strip span {
                color: #5f6f82;
                display: block;
                font-size: 0.86rem;
                font-weight: 700;
                margin-bottom: 0.45rem;
            }

            .metric-card strong {
                color: #0f766e;
                display: block;
                font-size: 2rem;
                font-weight: 760;
                line-height: 1.05;
            }

            .metric-card small {
                color: #64748b;
                display: block;
                font-size: 0.82rem;
                margin-top: 0.5rem;
            }

            .metric-card--compact {
                min-height: 84px;
                padding: 0.85rem;
            }

            .metric-card--compact strong {
                font-size: 1.55rem;
            }

            .status-strip {
                align-items: center;
                background: #ffffff;
                border: 1px solid #cfdde9;
                border-radius: 8px;
                display: grid;
                gap: 0.75rem;
                grid-template-columns: 1fr 1fr 1fr;
                margin: 1rem 0 1.25rem;
                padding: 1rem;
            }

            .status-strip strong {
                color: #18212f;
                display: block;
                font-weight: 650;
                overflow: hidden;
                text-overflow: ellipsis;
                white-space: nowrap;
            }

            [data-testid="stSidebar"] {
                background: #ffffff;
                border-right: 1px solid #d9e2ec;
            }

            [data-testid="stSidebar"] * {
                color: #18212f;
            }

            [data-testid="stSidebar"] [data-testid="stAlert"] {
                background: #eef6ff;
                border: 1px solid #bfd7ee;
            }

            [data-testid="stFileUploaderDropzone"] {
                background: #f8fafc;
                border: 1px dashed #94a3b8;
                border-radius: 8px;
            }

            [data-testid="stFileUploaderDropzone"] * {
                color: #18212f !important;
            }

            [data-baseweb="select"] > div {
                background: #ffffff;
                border-color: #cbd5e1;
                color: #18212f;
            }

            [data-baseweb="tag"] {
                background: #ccfbf1;
                color: #134e4a;
            }

            h2, h3 {
                color: #18212f;
                letter-spacing: 0;
            }

            .stTabs [data-baseweb="tab-list"] {
                gap: 0.25rem;
            }

            .stTabs [data-baseweb="tab"] {
                border-radius: 6px 6px 0 0;
            }

            .stTabs [aria-selected="true"] {
                color: #0f766e;
                font-weight: 750;
            }

            .note-box {
                background: #fff7ed;
                border: 1px solid #fed7aa;
                border-radius: 8px;
                color: #7c2d12;
                font-weight: 650;
                margin-top: 1.25rem;
                padding: 1rem;
            }

            .success-box {
                background: #ecfdf5;
                border: 1px solid #a7f3d0;
                border-radius: 8px;
                color: #065f46;
                font-weight: 650;
                margin: 1rem 0;
                padding: 1rem;
            }

            .team-timeline {
                background: #ffffff;
                border: 1px solid #d9e2ec;
                border-radius: 8px;
                margin: 0.85rem 0;
                padding: 1rem;
            }

            .team-timeline h4 {
                color: #18212f;
                font-size: 1rem;
                margin: 0 0 0.8rem;
            }

            .period-grid {
                display: grid;
                gap: 0.75rem;
                grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
            }

            .period-card {
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                padding: 0.85rem;
            }

            .period-card--affected {
                background: #fef2f2;
                border-color: #f87171;
            }

            .period-card--related {
                background: #fffbeb;
                border-color: #facc15;
            }

            .period-card--clear {
                background: #ffffff;
                border-color: #d9e2ec;
            }

            .period-card__top {
                align-items: center;
                display: flex;
                gap: 0.75rem;
                justify-content: space-between;
                margin-bottom: 0.5rem;
            }

            .period-card__top strong {
                color: #18212f;
                font-weight: 800;
            }

            .period-card__badges {
                align-items: center;
                display: flex;
                flex-wrap: wrap;
                gap: 0.35rem;
                justify-content: flex-end;
            }

            .period-badge {
                border-radius: 999px;
                font-size: 0.76rem;
                font-weight: 800;
                padding: 0.2rem 0.5rem;
            }

            .period-badge--type {
                background: #e0f2fe;
                color: #075985;
            }

            .period-badge--affected {
                background: #fee2e2;
                color: #991b1b;
            }

            .period-badge--related {
                background: #fef3c7;
                color: #92400e;
            }

            .period-badge--clear {
                background: #f1f5f9;
                color: #475569;
            }

            .period-card p {
                color: #334155;
                margin: 0 0 0.45rem;
            }

            .period-card small {
                color: #64748b;
                font-weight: 650;
            }

            .timeline-flags {
                display: grid;
                gap: 0.45rem;
                margin-top: 0.75rem;
            }

            .timeline-flag {
                border-radius: 6px;
                padding: 0.55rem;
            }

            .timeline-flag--affected {
                background: #fee2e2;
                border: 1px solid #fecaca;
            }

            .timeline-flag--related {
                background: #fef3c7;
                border: 1px solid #fde68a;
            }

            .timeline-flag strong {
                color: #18212f;
                display: block;
                font-size: 0.78rem;
                font-weight: 850;
                margin-bottom: 0.25rem;
            }

            .timeline-flag span,
            .timeline-flag small {
                color: #475569;
                display: block;
                font-size: 0.76rem;
                font-weight: 650;
                line-height: 1.35;
            }

            .rest-legend {
                align-items: center;
                display: flex;
                flex-wrap: wrap;
                gap: 0.45rem;
                margin: 0.75rem 0 1rem;
            }

            .rest-badge {
                border-radius: 999px;
                font-size: 0.78rem;
                font-weight: 800;
                padding: 0.25rem 0.6rem;
            }

            .rest-badge--overlap {
                background: #fee2e2;
                color: #991b1b;
            }

            .rest-badge--under_10h {
                background: #ffedd5;
                color: #9a3412;
            }

            .rest-badge--under_12h {
                background: #fef3c7;
                color: #92400e;
            }

            .rest-badge--normal {
                background: #ccfbf1;
                color: #134e4a;
            }

            @media (max-width: 900px) {
                .app-hero,
                .status-strip {
                    grid-template-columns: 1fr;
                }

                .app-hero {
                    display: block;
                }

                .hero-pill {
                    display: inline-block;
                    margin-top: 1rem;
                }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
