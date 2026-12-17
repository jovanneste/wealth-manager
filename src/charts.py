import io
import base64
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime

COLORS = ["#e3672c", "#7c5cbf", "#ca8a04", "#2c6e63", "#c9551f", "#1f8a4c"]


def _parse_date(entry) -> datetime:
    return datetime.fromisoformat(entry["submitted_at"])


def _to_png_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


def wealth_over_time_chart(entries) -> str:
    if len(entries) < 2:
        return ""

    dates = [_parse_date(e) for e in entries]
    totals = [e["total_gbp"] - e["freetrade_isa_gbp"] for e in entries]

    fig, ax = plt.subplots(figsize=(8, 4), dpi=160)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#ffffff")

    ax.plot(dates, totals, linewidth=2.6, color="#e3672c",
            solid_capstyle="round", zorder=3)
    ax.plot(dates[-1], totals[-1], marker="o", markersize=7,
            color="#e3672c", markeredgecolor="#ffffff", markeredgewidth=1.5, zorder=4)

    ax.fill_between(dates, totals, min(totals) * 0.98 if min(totals) > 0 else 0,
                     color="#e3672c", alpha=0.08, zorder=2)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=7))
    fig.autofmt_xdate(rotation=0, ha="center")

    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    ax.tick_params(axis="both", labelsize=9, colors="#716a5c", length=0)
    ax.grid(axis="y", linestyle="-", linewidth=0.8, color="#ece6dc", zorder=1)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.margins(x=0.03, y=0.15)

    plt.tight_layout(pad=1.2)
    return _to_png_b64(fig)


def savings_over_time_chart(entries) -> str:
    if len(entries) < 2:
        return ""

    dates = [_parse_date(e) for e in entries]

    series = [
        ("Spring",             [e["revolut_savings_gbp"] for e in entries],                              "#7c5cbf"),
        ("Zopa",               [e["zopa_gbp"] for e in entries],                                         "#ca8a04"),
        ("Revolut sav. (EUR)", [e["revolut_savings_eur"] * e["eur_to_gbp_rate"] for e in entries],       "#2c6e63"),
        ("Revolut car (EUR)",  [e["revolut_car_eur"]     * e["eur_to_gbp_rate"] for e in entries],       "#c9551f"),
        ("Emergency Fund",     [e["trade_republic_eur"]  * e["eur_to_gbp_rate"] for e in entries],       "#1f8a4c"),
    ]
    totals = [
        e["revolut_savings_gbp"] + e["zopa_gbp"] +
        (e["revolut_savings_eur"] + e["revolut_car_eur"] + e["trade_republic_eur"]) * e["eur_to_gbp_rate"]
        for e in entries
    ]

    fig, ax = plt.subplots(figsize=(8, 4.5))
    for label, values, color in series:
        ax.plot(dates, values, marker="o", linewidth=1.8, color=color, markersize=4, label=label)
    ax.plot(dates, totals, marker="s", linewidth=2.5, color="#17140f",
            markersize=5, label="Total savings", linestyle="--", zorder=5)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m/%y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate()
    ax.set_ylabel("GBP £", fontsize=10)
    ax.set_title("Savings Accounts Over Time (£ equivalent)", fontsize=13, fontweight="bold")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    plt.tight_layout()
    return _to_png_b64(fig)


def isa_over_time_chart(entries) -> str:
    if len(entries) < 2:
        return ""

    dates = [_parse_date(e) for e in entries]
    values = [e["freetrade_isa_gbp"] for e in entries]

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(dates, values, marker="o", linewidth=2, color="#e3672c", markersize=5)
    ax.fill_between(dates, values, alpha=0.08, color="#e3672c")

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m/%y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate()
    ax.set_ylabel("GBP £", fontsize=10)
    ax.set_title("Freetrade ISA Over Time", fontsize=13, fontweight="bold")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)
    plt.tight_layout()
    return _to_png_b64(fig)


def savings_pie_chart(entry) -> str:
    rate = entry["eur_to_gbp_rate"]
    accounts = [
        {"name": "Spring",             "gbp": entry["revolut_savings_gbp"]},
        {"name": "Zopa",               "gbp": entry["zopa_gbp"]},
        {"name": "Revolut sav. (EUR)", "gbp": entry["revolut_savings_eur"] * rate},
        {"name": "Revolut car (EUR)",  "gbp": entry["revolut_car_eur"] * rate},
        {"name": "Emergency Fund",     "gbp": entry["trade_republic_eur"] * rate},
    ]
    return breakdown_pie_chart(accounts)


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
