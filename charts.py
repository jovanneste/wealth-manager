import io
import base64
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

COLORS = ["#2563eb", "#7c3aed", "#0891b2", "#059669", "#d97706", "#dc2626"]


def _parse_date(entry) -> datetime:
    return datetime.fromisoformat(entry["submitted_at"])


def _to_png_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130)
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


def wealth_over_time_chart(entries) -> str:
    if len(entries) < 2:
        return ""

    dates = [_parse_date(e) for e in entries]
    totals = [e["total_gbp"] for e in entries]

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(dates, totals, marker="o", linewidth=2, color="#2563eb", markersize=5)
    ax.fill_between(dates, totals, alpha=0.1, color="#2563eb")

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate()

    ax.set_ylabel("Total (GBP £)", fontsize=10)
    ax.set_title("Total Wealth Over Time", fontsize=13, fontweight="bold")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)

    plt.tight_layout()
    return _to_png_b64(fig)


def breakdown_pie_chart(accounts: list) -> str:
    labels = [a["name"] for a in accounts]
    values = [a["gbp"] for a in accounts]

    fig, ax = plt.subplots(figsize=(7, 4.5))
    wedges, texts, autotexts = ax.pie(
        values,
        labels=None,
        colors=COLORS,
        autopct=lambda p: f"{p:.1f}%" if p > 3 else "",
        startangle=140,
        pctdistance=0.75,
        wedgeprops={"linewidth": 1.5, "edgecolor": "white"},
    )
    for at in autotexts:
        at.set_fontsize(8)
        at.set_color("white")
        at.set_fontweight("bold")

    ax.legend(
        wedges,
        [f"{l}  £{v:,.0f}" for l, v in zip(labels, values)],
        loc="lower center",
        bbox_to_anchor=(0.5, -0.22),
        ncol=2,
        fontsize=8,
        frameon=False,
    )
    ax.set_title("Account Breakdown", fontsize=13, fontweight="bold", pad=12)

    plt.tight_layout()
    return _to_png_b64(fig)
