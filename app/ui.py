import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

PURPLE = "#534AB7"
PURPLE_DARK = "#3C3489"
PURPLE_LIGHT = "#CECBF6"
FRAUD = "#D85A30"
GREY = "#9A99A6"
GREEN = "#1D9E75"

pio.templates["fraud"] = go.layout.Template(
    layout=dict(
        font=dict(family="Inter, Segoe UI, sans-serif", size=13, color="#2a2a33"),
        colorway=[PURPLE, FRAUD, GREY, PURPLE_LIGHT, GREEN],
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=40, b=10),
        xaxis=dict(gridcolor="#ececf2", zeroline=False),
        yaxis=dict(gridcolor="#ececf2", zeroline=False),
        legend=dict(orientation="h", y=1.08, x=0),
    )
)
pio.templates.default = "fraud"

CSS = """
<style>
.block-container {padding-top: 1.6rem; max-width: 1400px;}
.page-sub {color:#6b6a78; margin-top:-0.6rem; margin-bottom:1.2rem; font-size:1.02rem;}
.badge {display:inline-block; padding:2px 10px; border-radius:12px; font-weight:600; font-size:0.85rem;}
.badge-fraud {background:#FBE4DC; color:#A63F1C;}
.badge-ok {background:#DDF3EA; color:#146B50;}
.signal {border:1px solid #e4e3ee; border-radius:10px; padding:12px 14px; height:100%;}
.signal .lbl {color:#6b6a78; font-size:0.82rem;}
.signal .val {font-size:1.45rem; font-weight:700; line-height:1.3;}
.signal .note {font-size:0.8rem; color:#6b6a78;}
.signal.hot {border-color:#F0B8A4; background:#FDF3EF;}
.signal.hot .val {color:#A63F1C;}
.check {padding:6px 0; border-bottom:1px solid #f0eff5;}
div[data-testid="stMetricValue"] {font-size:1.7rem;}
</style>
"""


def page(title, subtitle):
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    st.markdown(f'<div class="page-sub">{subtitle}</div>', unsafe_allow_html=True)


def badge(is_fraud):
    if is_fraud:
        return '<span class="badge badge-fraud">FRAUD</span>'
    return '<span class="badge badge-ok">LEGITIMATE</span>'


def signal(label, value, note="", hot=False):
    cls = "signal hot" if hot else "signal"
    st.markdown(f'<div class="{cls}"><div class="lbl">{label}</div>'
                f'<div class="val">{value}</div><div class="note">{note}</div></div>',
                unsafe_allow_html=True)


def styled(df, decimals=1):
    fmt = {c: (lambda v: f"{v:,.0f}") for c in df.select_dtypes("integer").columns}
    fmt |= {c: (lambda v, d=decimals: f"{v:,.{d}f}") for c in df.select_dtypes("float").columns}
    return df.style.format(fmt, na_rep="–")


def n(value):
    return f"{int(value):,}"
