from __future__ import annotations

import altair as alt
import pandas as pd

from .rest import SEVERITY_ORDER


SEVERITY_COLORS = {
    "overlap": "#dc2626",
    "under_10h": "#f97316",
    "under_12h": "#f59e0b",
    "normal": "#0f766e",
}


def rest_distribution_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(df, ["rest_hours", "severity", "transition_type"])
    return (
        alt.Chart(source)
        .mark_bar()
        .encode(
            x=alt.X(
                "rest_hours:Q",
                bin=alt.Bin(step=2),
                title="Effective rest hours",
            ),
            y=alt.Y("count():Q", title="Intervals"),
            color=_severity_color(),
            tooltip=[
                alt.Tooltip("severity:N", title="Severity"),
                alt.Tooltip("count():Q", title="Intervals"),
            ],
        )
        .properties(height=280)
    )


def team_rest_risk_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(df, ["team", "is_under_12h", "is_overlap"])
    if source.empty:
        risk = pd.DataFrame(columns=["team", "metric", "count", "total_risk"])
    else:
        source = source.copy()
        source["is_under_12h"] = source["is_under_12h"].astype(bool)
        source["is_overlap"] = source["is_overlap"].astype(bool)
        grouped = (
            source.groupby("team", as_index=False)
            .agg(
                under_12h=("is_under_12h", "sum"),
                overlaps=("is_overlap", "sum"),
            )
            .assign(total_risk=lambda frame: frame["under_12h"] + frame["overlaps"])
            .sort_values(["total_risk", "under_12h", "overlaps"], ascending=False)
        )
        risk = grouped.melt(
            id_vars=["team", "total_risk"],
            value_vars=["under_12h", "overlaps"],
            var_name="metric",
            value_name="count",
        )

    return (
        alt.Chart(risk)
        .mark_bar()
        .encode(
            x=alt.X("count:Q", title="Intervals"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("total_risk", order="descending"),
                title="Team",
            ),
            color=alt.Color(
                "metric:N",
                scale=alt.Scale(
                    domain=["under_12h", "overlaps"],
                    range=["#f59e0b", "#dc2626"],
                ),
                title="Risk",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("metric:N", title="Metric"),
                alt.Tooltip("count:Q", title="Intervals"),
            ],
        )
        .properties(height=280)
    )


def travel_to_game_chart(df: pd.DataFrame) -> alt.LayerChart:
    source = _ensure_columns(
        df,
        ["current_date", "rest_hours", "severity", "team", "current_period_id", "transition_type"],
    )
    travel = source[source["transition_type"] == "TDP->GDP"].copy()
    rule_source = pd.DataFrame({"rest_hours": [12]})

    points = (
        alt.Chart(travel)
        .mark_circle(size=58, opacity=0.78)
        .encode(
            x=alt.X("current_date:T", title="Game date"),
            y=alt.Y("rest_hours:Q", title="Rest after travel"),
            color=_severity_color(),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("current_period_id:N", title="Game period"),
                alt.Tooltip("current_date:T", title="Date"),
                alt.Tooltip("rest_hours:Q", title="Rest hours", format=".1f"),
                alt.Tooltip("severity:N", title="Severity"),
            ],
        )
    )
    threshold = (
        alt.Chart(rule_source)
        .mark_rule(color="#64748b", strokeDash=[5, 4])
        .encode(y="rest_hours:Q")
    )
    return (points + threshold).properties(height=280)


def monthly_rest_heatmap(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        ["team", "current_month", "rest_hours", "is_under_12h", "is_overlap"],
    )
    if source.empty:
        heatmap = pd.DataFrame(
            columns=[
                "team",
                "current_month",
                "median_rest_hours",
                "under_12h",
                "overlaps",
            ]
        )
    else:
        source = source.copy()
        source["is_under_12h"] = source["is_under_12h"].astype(bool)
        source["is_overlap"] = source["is_overlap"].astype(bool)
        heatmap = (
            source.groupby(["team", "current_month"], as_index=False)
            .agg(
                median_rest_hours=("rest_hours", "median"),
                under_12h=("is_under_12h", "sum"),
                overlaps=("is_overlap", "sum"),
            )
            .sort_values(["team", "current_month"])
        )

    return (
        alt.Chart(heatmap)
        .mark_rect()
        .encode(
            x=alt.X("current_month:O", title="Month"),
            y=alt.Y("team:N", title="Team"),
            color=alt.Color(
                "median_rest_hours:Q",
                scale=alt.Scale(scheme="redyellowgreen"),
                title="Median rest hours",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("current_month:O", title="Month"),
                alt.Tooltip(
                    "median_rest_hours:Q",
                    title="Median rest hours",
                    format=".1f",
                ),
                alt.Tooltip("under_12h:Q", title="<12h"),
                alt.Tooltip("overlaps:Q", title="Overlaps"),
            ],
        )
        .properties(height=320)
    )


def team_average_rest_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        [
            "team",
            "average_rest_hours",
            "average_rest",
            "total_rest_hours",
            "total_rest",
            "interval_count",
            "overlap_count",
        ],
    )
    return (
        alt.Chart(source)
        .mark_bar(color="#0f766e")
        .encode(
            x=alt.X("average_rest_hours:Q", title="Average rest hours"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("average_rest_hours", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("average_rest:N", title="Average rest"),
                alt.Tooltip("total_rest:N", title="Total rest"),
                alt.Tooltip("total_rest_hours:Q", title="Total rest hours", format=".1f"),
                alt.Tooltip("interval_count:Q", title="Intervals"),
                alt.Tooltip("overlap_count:Q", title="Overlaps"),
            ],
        )
        .properties(height=360)
    )


def team_average_tdp_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        [
            "team",
            "average_tdp_hours",
            "average_tdp",
            "total_tdp_hours",
            "total_tdp",
            "tdp_count",
        ],
    )
    return (
        alt.Chart(source)
        .mark_bar(color="#2563eb")
        .encode(
            x=alt.X("average_tdp_hours:Q", title="Average TDP hours"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("average_tdp_hours", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("average_tdp:N", title="Average TDP"),
                alt.Tooltip("total_tdp:N", title="Total TDP"),
                alt.Tooltip("total_tdp_hours:Q", title="Total TDP hours", format=".1f"),
                alt.Tooltip("tdp_count:Q", title="TDP count"),
            ],
        )
        .properties(height=360)
    )


def team_tdp_count_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(df, ["team", "tdp_count"])
    return (
        alt.Chart(source)
        .mark_bar(color="#7c3aed")
        .encode(
            x=alt.X("tdp_count:Q", title="TDP periods"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("tdp_count", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("tdp_count:Q", title="TDP periods"),
            ],
        )
        .properties(height=360)
    )


def team_free_days_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        [
            "team",
            "free_day_count",
            "free_day_share",
            "adp_day_count",
            "season_days",
            "season_start",
            "season_end",
        ],
    )
    return (
        alt.Chart(source)
        .mark_bar(color="#f97316")
        .encode(
            x=alt.X("free_day_count:Q", title="Free days"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("free_day_count", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("free_day_count:Q", title="Free days"),
                alt.Tooltip(
                    "free_day_share:Q",
                    title="Free day share (%)",
                    format=".1f",
                ),
                alt.Tooltip("adp_day_count:Q", title="ADP days"),
                alt.Tooltip("season_days:Q", title="Season days"),
                alt.Tooltip("season_start:N", title="Start"),
                alt.Tooltip("season_end:N", title="End"),
            ],
        )
        .properties(height=360)
    )


def gdp_finish_time_heatmap(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        [
            "team",
            "finish_time_bucket",
            "finish_bucket_minutes",
            "finish_count",
            "finish_share",
            "gdp_count",
            "average_finish_time",
            "average_finish_minutes",
            "latest_finish_time",
        ],
    )
    return (
        alt.Chart(source)
        .mark_rect()
        .encode(
            x=alt.X(
                "finish_time_bucket:N",
                sort=alt.SortField("finish_bucket_minutes", order="ascending"),
                title="GDP finish time bucket",
            ),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("average_finish_minutes", order="descending"),
                title="Team",
            ),
            color=alt.Color(
                "finish_count:Q",
                scale=alt.Scale(scheme="yelloworangered"),
                title="Games",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("finish_time_bucket:N", title="Finish bucket"),
                alt.Tooltip("finish_count:Q", title="Games"),
                alt.Tooltip(
                    "finish_share:Q",
                    title="Bucket share (%)",
                    format=".1f",
                ),
                alt.Tooltip("average_finish_time:N", title="Average finish"),
                alt.Tooltip("latest_finish_time:N", title="Latest finish"),
                alt.Tooltip("gdp_count:Q", title="GDP count"),
            ],
        )
        .properties(height=360)
    )


def max_consecutive_adp_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        ["team", "start_date", "end_date", "consecutive_days"],
    )
    if not source.empty:
        source = (
            source.sort_values(
                ["consecutive_days", "team", "start_date"],
                ascending=[False, True, True],
            )
            .drop_duplicates("team")
            .copy()
        )
    return (
        alt.Chart(source)
        .mark_bar(color="#be123c")
        .encode(
            x=alt.X("consecutive_days:Q", title="Consecutive ADP days"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("consecutive_days", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("consecutive_days:Q", title="Days"),
                alt.Tooltip("start_date:N", title="Start"),
                alt.Tooltip("end_date:N", title="End"),
            ],
        )
        .properties(height=360)
    )


def max_consecutive_free_days_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(
        df,
        [
            "team",
            "free_start_date",
            "free_end_date",
            "consecutive_free_days",
            "free_day_count",
            "season_days",
        ],
    )
    if not source.empty:
        source = (
            source.sort_values(
                ["consecutive_free_days", "team", "free_start_date"],
                ascending=[False, True, True],
            )
            .drop_duplicates("team")
            .copy()
        )
    return (
        alt.Chart(source)
        .mark_bar(color="#0284c7")
        .encode(
            x=alt.X("consecutive_free_days:Q", title="Consecutive free days"),
            y=alt.Y(
                "team:N",
                sort=alt.SortField("consecutive_free_days", order="descending"),
                title="Team",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("consecutive_free_days:Q", title="Days"),
                alt.Tooltip("free_start_date:N", title="Start"),
                alt.Tooltip("free_end_date:N", title="End"),
                alt.Tooltip("free_day_count:Q", title="Free days"),
                alt.Tooltip("season_days:Q", title="Season days"),
            ],
        )
        .properties(height=360)
    )


def home_away_games_chart(df: pd.DataFrame) -> alt.Chart:
    source = _ensure_columns(df, ["team", "home_away", "game_count"])
    return (
        alt.Chart(source)
        .mark_bar()
        .encode(
            x=alt.X(
                "team:N",
                sort=alt.SortField("team", order="ascending"),
                title="Team",
                axis=alt.Axis(labelAngle=-45),
            ),
            xOffset=alt.XOffset("home_away:N", title="Home/away"),
            y=alt.Y("game_count:Q", title="Games"),
            color=alt.Color(
                "home_away:N",
                scale=alt.Scale(
                    domain=["HOME", "AWAY"],
                    range=["#0f766e", "#2563eb"],
                ),
                title="Home/away",
            ),
            tooltip=[
                alt.Tooltip("team:N", title="Team"),
                alt.Tooltip("home_away:N", title="Home/away"),
                alt.Tooltip("game_count:Q", title="Games"),
            ],
        )
        .properties(height=360)
    )


def _severity_color() -> alt.Color:
    return alt.Color(
        "severity:N",
        scale=alt.Scale(
            domain=list(SEVERITY_ORDER),
            range=[SEVERITY_COLORS[item] for item in SEVERITY_ORDER],
        ),
        sort=list(SEVERITY_ORDER),
        title="Severity",
    )


def _ensure_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    if df.empty and not len(df.columns):
        return pd.DataFrame(columns=columns)

    source = df.copy()
    for column in columns:
        if column not in source:
            source[column] = pd.Series(dtype="object")
    return source
