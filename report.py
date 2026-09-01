from datetime import datetime
from jinja2 import Environment, FileSystemLoader
import os
from charts import wealth_over_time_chart, breakdown_pie_chart
from goals import get_goals

_env = Environment(loader=FileSystemLoader(os.path.join(os.path.dirname(__file__), "templates")))


def _pct_change(current: float, previous: float) -> float | None:
    if previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def _fmt_pct(pct: float | None) -> str | None:
    if pct is None:
        return None
    sign = "+" if pct >= 0 else ""
    return f"{sign}{pct:.1f}%"


def _days_between(prev_entry, current_entry) -> int:
    fmt = "%Y-%m-%d %H:%M:%S"
    try:
        d1 = datetime.strptime(prev_entry["submitted_at"][:19], fmt)
        d2 = datetime.strptime(current_entry["submitted_at"][:19], fmt)
        return max((d2 - d1).days, 1)
    except Exception:
        return 0


def _build_changes(current_entry, prev, rate: float) -> list[dict] | None:
    if not prev:
        return None

    rows = [
        {
            "name": "Freetrade ISA",
            "symbol": "£",
            "current": current_entry["freetrade_isa_gbp"],
            "previous": prev["freetrade_isa_gbp"],
        },
        {
            "name": "Revolut savings (GBP)",
            "symbol": "£",
            "current": current_entry["revolut_savings_gbp"],
            "previous": prev["revolut_savings_gbp"],
        },
        {
            "name": "Zopa savings",
            "symbol": "£",
            "current": current_entry["zopa_gbp"],
            "previous": prev["zopa_gbp"],
        },
        {
            "name": "Revolut savings (EUR)",
            "symbol": "€",
            "current": current_entry["revolut_savings_eur"],
            "previous": prev["revolut_savings_eur"],
        },
        {
            "name": "Revolut car pot (EUR)",
            "symbol": "€",
            "current": current_entry["revolut_car_eur"],
            "previous": prev["revolut_car_eur"],
        },
        {
            "name": "Emergency fund (EUR)",
            "symbol": "€",
            "current": current_entry["trade_republic_eur"],
            "previous": prev["trade_republic_eur"],
        },
    ]

    for r in rows:
        r["diff"] = round(r["current"] - r["previous"], 2)
        r["pct"] = _fmt_pct(_pct_change(r["current"], r["previous"]))
        r["up"] = r["diff"] >= 0

    return rows


def _build_outflow(current_entry, prev, rate: float) -> dict | None:
    """Returns outflow info if any savings account (not ISA) decreased."""
    if not prev:
        return None

    savings_accounts = [
        {
            "name": "Emergency fund (EUR)",
            "symbol": "€",
            "current": current_entry["trade_republic_eur"],
            "previous": prev["trade_republic_eur"],
            "to_gbp": rate,
        },
        {
            "name": "Revolut savings (EUR)",
            "symbol": "€",
            "current": current_entry["revolut_savings_eur"],
            "previous": prev["revolut_savings_eur"],
            "to_gbp": rate,
        },
        {
            "name": "Revolut car pot (EUR)",
            "symbol": "€",
            "current": current_entry["revolut_car_eur"],
            "previous": prev["revolut_car_eur"],
            "to_gbp": rate,
        },
        {
            "name": "Revolut savings (GBP)",
            "symbol": "£",
            "current": current_entry["revolut_savings_gbp"],
            "previous": prev["revolut_savings_gbp"],
            "to_gbp": 1.0,
        },
    ]

    outflows = []
    for a in savings_accounts:
        diff = round(a["current"] - a["previous"], 2)
        if diff < 0:
            outflows.append({
                "name": a["name"],
                "symbol": a["symbol"],
                "amount": abs(diff),
                "gbp": round(abs(diff) * a["to_gbp"], 2),
            })

    if not outflows:
        return None

    return {
        "total_gbp": round(sum(o["gbp"] for o in outflows), 2),
        "lines": outflows,
    }


def build_report_html(current_entry, all_entries, rate: float) -> str:
    entries_list = list(all_entries)
    prev = entries_list[-2] if len(entries_list) >= 2 else None

    total_change = None
    total_pct = None
    if prev:
        total_change = round(current_entry["total_gbp"] - prev["total_gbp"], 2)
        total_pct = _fmt_pct(_pct_change(current_entry["total_gbp"], prev["total_gbp"]))

    accounts = [
        {
            "name": "Freetrade ISA",
            "original": f"£{current_entry['freetrade_isa_gbp']:,.2f}",
            "gbp": current_entry["freetrade_isa_gbp"],
        },
        {
            "name": "Revolut savings account (GBP)",
            "original": f"£{current_entry['revolut_savings_gbp']:,.2f}",
            "gbp": current_entry["revolut_savings_gbp"],
        },
        {
            "name": "Zopa savings",
            "original": f"£{current_entry['zopa_gbp']:,.2f}",
            "gbp": current_entry["zopa_gbp"],
        },
        {
            "name": "Revolut savings (EUR)",
            "original": f"€{current_entry['revolut_savings_eur']:,.2f}",
            "gbp": round(current_entry["revolut_savings_eur"] * rate, 2),
        },
        {
            "name": "Revolut car pot (EUR)",
            "original": f"€{current_entry['revolut_car_eur']:,.2f}",
            "gbp": round(current_entry["revolut_car_eur"] * rate, 2),
        },
        {
            "name": "Trade Republic emergency fund",
            "original": f"€{current_entry['trade_republic_eur']:,.2f}",
            "gbp": round(current_entry["trade_republic_eur"] * rate, 2),
        },
    ]

    days = _days_between(prev, current_entry) if prev else None
    changes = _build_changes(current_entry, prev, rate)
    outflow = _build_outflow(current_entry, prev, rate)
    chart_total = wealth_over_time_chart(entries_list)
    chart_breakdown = breakdown_pie_chart(accounts)
    goals = get_goals(current_entry)

    template = _env.get_template("report_email.html")
    return template.render(
        date=datetime.now().strftime("%d %B %Y"),
        total_gbp=current_entry["total_gbp"],
        total_ex_isa=round(current_entry["total_gbp"] - current_entry["freetrade_isa_gbp"], 2),
        total_change=total_change,
        total_pct=total_pct,
        accounts=accounts,
        days=days,
        changes=changes,
        outflow=outflow,
        rate=rate,
        chart_total=chart_total,
        chart_breakdown=chart_breakdown,
        goals=goals,
    )
