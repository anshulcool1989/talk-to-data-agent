"""Draws the charts the agent asks for, using only query results."""

from datetime import date

import altair as alt
import pandas as pd

from talk_to_data.agent import Chart

# Colorblind-checked colors. Their order matters, so keep it.
COLORS = {
    "light": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"],
    "dark": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c"],
}


def build_chart(chart: Chart, data: pd.DataFrame, theme: str = "light") -> alt.Chart:
    colors = COLORS["dark" if theme == "dark" else "light"]
    # Use fixed column names, because Altair treats characters such as "." and ":" in
    # column names as special.
    frame = pd.DataFrame({"x": data[chart.x], "y": data[chart.y].astype(float)})
    if chart.series:
        frame["series"] = data[chart.series].astype(object).fillna("Unknown").astype(str)

    is_date = frame["x"].dropna().map(lambda v: isinstance(v, date)).all()
    if is_date and chart.chart_type == "line":
        frame["x"] = pd.to_datetime(frame["x"])
        x_type = "temporal"
    else:
        # Treat other values, such as years, as labels so 2002 isn't shown as 2,002.
        frame["x"] = frame["x"].astype(object).map(
            lambda v: "Unknown" if pd.isna(v) else f"{v:g}" if isinstance(v, float) else str(v)
        )
        x_type = "nominal"

    # sort=None keeps the order of the query results.
    value = alt.Y("y:Q", title=chart.y, axis=alt.Axis(format="~s", gridOpacity=0.4))
    category = alt.X(
        "x",
        type=x_type,
        title=chart.x,
        sort=None,
        axis=alt.Axis(labelAngle=0, labelOverlap=True),
    )
    tooltip = [
        alt.Tooltip("x", type=x_type, title=chart.x),
        alt.Tooltip("y:Q", title=chart.y, format=",.2f"),
    ]
    encoding = {}
    if chart.series:
        order = list(dict.fromkeys(frame["series"]))
        encoding["color"] = alt.Color(
            "series:N",
            title=chart.series,
            sort=order,
            scale=alt.Scale(domain=order, range=colors[: len(order)]),
            legend=alt.Legend(orient="top"),
        )
        tooltip.insert(1, alt.Tooltip("series:N", title=chart.series))

    base = alt.Chart(frame)
    if chart.chart_type == "line":
        color = {} if chart.series else {"color": colors[0]}
        drawn = base.mark_line(
            strokeWidth=2, point=alt.OverlayMarkDef(size=64, filled=True), **color
        ).encode(x=category, y=value, tooltip=tooltip, **encoding).properties(height=340)
    else:
        # Horizontal bars leave room for long labels.
        if chart.series:
            encoding["yOffset"] = alt.YOffset("series:N", sort=order)
            bar = {"height": alt.RelativeBandSize(0.85)}
            height = alt.Step(max(24, 16 * len(order)))
        else:
            bar = {"height": alt.RelativeBandSize(0.7), "color": colors[0]}
            height = alt.Step(30)
        drawn = (
            base.mark_bar(cornerRadiusEnd=4, **bar)
            .encode(
                y=alt.Y("x:N", title=chart.x, sort=None, axis=alt.Axis(labelLimit=220)),
                x=alt.X("y:Q", title=chart.y, axis=alt.Axis(format="~s", gridOpacity=0.4)),
                tooltip=tooltip,
                **encoding,
            )
            .properties(height=height)
        )
    return drawn.properties(title=chart.title)
