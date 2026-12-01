import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyarrow.parquet as pq
from matplotlib.patches import Rectangle

W, H = 2000, 1830
ROW, HEAD, PAD, GAP = 22, 28, 8, 16
FACT = ("#FBEEDC", "#8A5A1E")
SCD = ("#EDEBFB", "#5A4FB0")
DIM = ("#E6F0FA", "#2F67A8")
LINE = "#5F5E5A"

LAYOUT = {
    "fact_customer_daily": (30, 60, FACT),
    "dim_customer": (420, 20, SCD),
    "dim_card": (1250, 70, SCD),
    "dim_date": (40, 640, DIM),
    "fact_transaction": (790, 600, FACT),
    "dim_merchant": (1630, 720, SCD),
    "dim_time": (60, 1090, DIM),
    "dim_channel": (40, 1320, DIM),
    "dim_error": (400, 1450, DIM),
    "dim_location": (900, 1540, DIM),
}
TAGS = {
    "fact_transaction": {"transaction_id": "PK, DD", **{k: "FK" for k in ["date_key", "time_key", "customer_sk",
                         "card_sk", "merchant_sk", "location_sk", "channel_key", "error_key"]},
                         "amount": "measure", "is_fraud": "label",
                         **{k: "behavior" for k in ["prior_txn_count", "amount_zscore", "minutes_since_last_txn",
                                                    "txn_count_24h", "is_new_merchant", "is_new_city",
                                                    "distance_from_home_km"]}},
    "fact_customer_daily": {"customer_sk": "PK, FK", "date_key": "PK, FK"},
    "dim_customer": {"customer_sk": "PK", "user_id": "NK", "version": "SCD2", "effective_from": "SCD2",
                     "effective_to": "SCD2", "is_current": "SCD2", "age_band": "tracked", "spend_tier": "tracked",
                     "person_hash": "hashed"},
    "dim_card": {"card_sk": "PK", "user_id": "NK", "card_index": "NK", "version": "SCD2", "effective_from": "SCD2",
                 "effective_to": "SCD2", "is_current": "SCD2", "pin_status": "tracked", "card_number_hash": "hashed"},
    "dim_merchant": {"merchant_sk": "PK", "merchant_id": "NK", "mcc": "NK", "mcc_description": "ref",
                     "mcc_category": "ref", "current_activity_level": "SCD3", "previous_activity_level": "SCD3",
                     "activity_level_changed": "SCD3", "activity_effective_year": "SCD3"},
    "dim_date": {"date_key": "PK", "is_holiday": "ref", "holiday_name": "ref"},
    "dim_time": {"time_key": "PK"},
    "dim_channel": {"channel_key": "PK"},
    "dim_error": {"error_key": "PK"},
    "dim_location": {"location_sk": "PK", "division": "ref", "region": "ref", "latitude": "ref", "longitude": "ref"},
}
LINKS = [("fact_transaction", t) for t in ["dim_date", "dim_time", "dim_channel", "dim_error", "dim_location",
                                           "dim_customer", "dim_card", "dim_merchant"]]
LINKS += [("fact_customer_daily", "dim_customer"), ("fact_customer_daily", "dim_date")]


def columns(dwh, table):
    return pq.ParquetDataset(os.path.join(dwh, table)).schema.names


def text_width(ax, renderer, s, **kw):
    t = ax.text(0, 0, s, **kw)
    w = t.get_window_extent(renderer).width
    t.remove()
    return w


def table_box(ax, renderer, name, cols, x, y, colors):
    fill, edge = colors
    tags = TAGS.get(name, {})
    name_w = max(text_width(ax, renderer, c, fontsize=10.5) for c in cols)
    tag_w = max([text_width(ax, renderer, t, fontsize=8.5) for t in tags.values()] or [0])
    head_w = text_width(ax, renderer, name, fontsize=12, fontweight="bold")
    w = max(PAD + name_w + (GAP + tag_w if tag_w else 0) + PAD, head_w + 2 * PAD)
    h = HEAD + ROW * len(cols) + 6
    ax.add_patch(Rectangle((x, y), w, HEAD, facecolor=fill, edgecolor="none"))
    ax.add_patch(Rectangle((x, y), w, h, facecolor="none", edgecolor=edge, linewidth=1.6))
    ax.text(x + w / 2, y + HEAD / 2, name, ha="center", va="center", fontsize=12, fontweight="bold")
    for i, c in enumerate(cols):
        cy = y + HEAD + ROW * (i + 0.5) + 2
        ax.text(x + PAD, cy, c, ha="left", va="center", fontsize=10.5)
        if c in tags:
            ax.text(x + PAD + name_w + GAP, cy, tags[c], ha="left", va="center", fontsize=8.5, color="#6b6a66")
    return x, y, w, h


def border_point(box, toward):
    x, y, w, h = box
    c = np.array([x + w / 2, y + h / 2])
    d = np.asarray(toward, float) - c
    scale = min((w / 2) / abs(d[0]) if d[0] else np.inf, (h / 2) / abs(d[1]) if d[1] else np.inf)
    return c + d * scale


def connect(ax, fact_box, dim_box):
    fc = np.array([fact_box[0] + fact_box[2] / 2, fact_box[1] + fact_box[3] / 2])
    dc = np.array([dim_box[0] + dim_box[2] / 2, dim_box[1] + dim_box[3] / 2])
    a, b = border_point(fact_box, dc), border_point(dim_box, fc)
    ax.plot([a[0], b[0]], [a[1], b[1]], color=LINE, linewidth=1.4, solid_capstyle="butt")
    u = (b - a) / np.linalg.norm(b - a)
    n = np.array([-u[1], u[0]])
    tip = a + 16 * u
    for side in (-1, 0, 1):
        ax.plot([tip[0], a[0] + side * 8 * n[0]], [tip[1], a[1] + side * 8 * n[1]], color=LINE, linewidth=1.4)
    bar = b - 9 * u
    ax.plot([bar[0] - 7 * n[0], bar[0] + 7 * n[0]], [bar[1] - 7 * n[1], bar[1] + 7 * n[1]], color=LINE,
            linewidth=1.6)


def draw(dwh, out_dir):
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    renderer = fig.canvas.get_renderer()
    boxes = {t: table_box(ax, renderer, t, columns(dwh, t), x, y, c) for t, (x, y, c) in LAYOUT.items()}
    for fact, dim in LINKS:
        connect(ax, boxes[fact], boxes[dim])
    for fmt in ("png", "svg"):
        fig.savefig(os.path.join(out_dir, f"erd.{fmt}"), dpi=200 if fmt == "png" else 100, facecolor="white")
    plt.close(fig)
    return boxes


def main(dwh, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    boxes = draw(dwh, out_dir)
    worst = max(b[0] + b[2] for b in boxes.values()), max(b[1] + b[3] for b in boxes.values())
    print("wrote erd.png and erd.svg to", out_dir, "| extent", [round(v) for v in worst])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/dwh", sys.argv[2] if len(sys.argv) > 2 else "docs/figures")
