"""
core/charts.py - Dynamic Plotly chart generation compatible with pandas 2.x/3.x.
"""

import pandas as pd
import plotly.express as px


def coerce_numeric_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Safely convert numeric-looking object columns without deprecated errors='ignore'."""
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == "object":
            converted = pd.to_numeric(out[col], errors="coerce")
            if converted.notna().any() and converted.isna().sum() <= out[col].isna().sum():
                out[col] = converted
    return out


def build_auto_chart(df: pd.DataFrame):
    """Choose and build a suitable Plotly figure for a SQL result DataFrame, or return None."""
    if df is None or len(df) == 0 or len(df.columns) < 2:
        return None

    typed_df = coerce_numeric_columns(df)
    numerics = typed_df.select_dtypes(include=["number"]).columns.tolist()
    categoricals = typed_df.select_dtypes(exclude=["number"]).columns.tolist()

    fig = None
    if len(numerics) > 0 and len(categoricals) > 0:
        x_col = categoricals[0]
        y_col = numerics[0]
        chart_df = typed_df.sort_values(by=y_col, ascending=False).head(20)

        if chart_df[x_col].nunique() <= 7:
            fig = px.pie(
                chart_df,
                names=x_col,
                values=y_col,
                hole=0.4,
                title=f"<b>{y_col.title()} by {x_col.title()}</b>",
                color_discrete_sequence=px.colors.qualitative.Pastel,
            )
            fig.update_traces(textposition="inside", textinfo="percent+label")
        else:
            fig = px.bar(
                chart_df,
                x=x_col,
                y=y_col,
                title=f"<b>Top {len(chart_df)} {x_col.title()} by {y_col.title()}</b>",
                color=y_col,
                color_continuous_scale="Viridis",
            )
    elif len(numerics) >= 2:
        x_col = numerics[0]
        y_col = numerics[1]
        fig = px.area(
            typed_df,
            x=x_col,
            y=y_col,
            title=f"<b>{y_col.title()} vs {x_col.title()}</b>",
            color_discrete_sequence=["#00b4d8"],
        )

    if fig is not None:
        fig.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=50, l=20, r=20, b=20),
        )
    return fig
