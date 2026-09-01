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
    ex_isa = [e["total_gbp"] - e["freetrade_isa_gbp"] for e in entries]

    fig, ax = plt.subplots(figsize=(8, 4))

    ax.plot(dates, totals, marker="o", linewidth=2, color="#2563eb",
            markersize=4, label="Total wealth")
    ax.fill_between(dates, totals, alpha=0.06, color="#2563eb")

    ax.plot(dates, ex_isa, marker="o", linewidth=2, color="#059669",
            markersize=4, label="Excl. Freetrade ISA", linestyle="--")
    ax.fill_between(dates, ex_isa, alpha=0.06, color="#059669")

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m/%Y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate()

    ax.set_ylabel("GBP £", fontsize=10)
    ax.set_title("Wealth Over Time", fontsize=13, fontweight="bold")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"£{x:,.0f}"))
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=9, frameon=False)

    plt.tight_layout()
    return _to_png_b64(fig)


def savings_over_time_chart(entries) -> str:
    if len(entries) < 2:
        return ""

    dates = [_parse_date(e) for e in entries]

    series = [
        ("Revolut (GBP)",      [e["revolut_savings_gbp"] for e in entries],                              "#2563eb"),
        ("Zopa",               [e["zopa_gbp"] for e in entries],                                         "#0891b2"),
        ("Revolut sav. (EUR)", [e["revolut_savings_eur"] * e["eur_to_gbp_rate"] for e in entries],       "#7c3aed"),
        ("Revolut car (EUR)",  [e["revolut_car_eur"]     * e["eur_to_gbp_rate"] for e in entries],       "#d97706"),
        ("Emergency Fund",     [e["trade_republic_eur"]  * e["eur_to_gbp_rate"] for e in entries],       "#059669"),
    ]
    totals = [
        e["revolut_savings_gbp"] + e["zopa_gbp"] +
        (e["revolut_savings_eur"] + e["revolut_car_eur"] + e["trade_republic_eur"]) * e["eur_to_gbp_rate"]
        for e in entries
    ]

    fig, ax = plt.subplots(figsize=(8, 4.5))
    for label, values, color in series:
        ax.plot(dates, values, marker="o", linewidth=1.8, color=color, markersize=4, label=label)
    ax.plot(dates, totals, marker="s", linewidth=2.5, color="#1e293b",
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
    ax.plot(dates, values, marker="o", linewidth=2, color="#7c3aed", markersize=5)
    ax.fill_between(dates, values, alpha=0.08, color="#7c3aed")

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
        {"name": "Revolut (GBP)",      "gbp": entry["revolut_savings_gbp"]},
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
