import os
from flask import Flask, render_template, request, flash, redirect, url_for
from dotenv import load_dotenv
from db import init_db, insert_entry, get_all_entries, get_last_two_entries
from currency import get_eur_to_gbp, compute_total_gbp
from report import build_report_html
from email_utils import send_report
import json
from goals import get_goals

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-change-me")


@app.before_request
def setup():
    init_db()


@app.route("/")
def index():
    return render_template("form.html")


@app.route("/submit", methods=["POST"])
def submit():
    try:
        form = {
            "freetrade_isa_gbp": float(request.form["freetrade_isa_gbp"]),
            "revolut_savings_eur": float(request.form["revolut_savings_eur"]),
            "revolut_car_eur": float(request.form["revolut_car_eur"]),
            "revolut_savings_gbp": float(request.form["revolut_savings_gbp"]),
            "trade_republic_eur": float(request.form["trade_republic_eur"]),
            "zopa_gbp": float(request.form["zopa_gbp"]),
        }
    except (KeyError, ValueError):
        flash("All fields are required and must be numbers.", "error")
        return redirect(url_for("index"))

    rate = get_eur_to_gbp()
    form["eur_to_gbp_rate"] = rate
    form["total_gbp"] = compute_total_gbp(form, rate)

    insert_entry(form)

    all_entries = get_all_entries()
    current = all_entries[-1]
    html = build_report_html(current, all_entries, rate)

    try:
        send_report(html)
        flash(
            f"Saved! Total: £{form['total_gbp']:,.2f} "
            f"(EUR→GBP rate: {rate:.4f}). Report emailed.",
            "success"
        )
    except Exception as e:
        flash(
            f"Saved! Total: £{form['total_gbp']:,.2f}. "
            f"Could not send email: {e}",
            "error"
        )

    return redirect(url_for("index"))


@app.route("/history")
def history():
    entries = list(get_all_entries())
    first_date = _fmt_date(entries[0]["submitted_at"]) if entries else None
    _budget = _budget_data(entries)

    return render_template("history.html",
        entries=reversed(entries),
        entry_count=len(entries),
        first_date=first_date,
        savings_growth=_savings_growth(entries),
        savings_summary=_savings_summary(entries),
        goals=_add_goal_etas(get_goals(entries[-1]), entries) if entries else None,
        isa_summary=_isa_summary(entries),
        since_first=_since_first(entries),
        chart_data_json=json.dumps(_build_chart_data(entries)),
        budget=_budget,
        budget_data_json=json.dumps(_budget),
    )


def _fmt_date(date_str: str) -> str:
    from datetime import datetime
    return datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%d %b %Y")


def _savings_summary(entries: list) -> dict | None:
    if not entries:
        return None
    latest = entries[-1]
    current = round(latest["total_gbp"] - latest["freetrade_isa_gbp"], 2)
    first_val = round(entries[0]["total_gbp"] - entries[0]["freetrade_isa_gbp"], 2)
    change = round(current - first_val, 2)
    if len(entries) >= 2 and first_val:
        p = round(change / first_val * 100, 1)
        pct = f"{'+' if p >= 0 else ''}{p:.1f}%"
        up = p >= 0
    else:
        pct, up = "—", True
    return {
        "current": current, "first": first_val, "change": change,
        "pct": pct, "up": up,
        "first_date": _fmt_date(entries[0]["submitted_at"]),
        "count": len(entries),
    }


def _isa_summary(entries: list) -> dict | None:
    if not entries:
        return None
    latest = entries[-1]
    current = latest["freetrade_isa_gbp"]
    first_val = entries[0]["freetrade_isa_gbp"]
    change = round(current - first_val, 2)
    if len(entries) >= 2 and first_val:
        p = round(change / first_val * 100, 1)
        pct = f"{'+' if p >= 0 else ''}{p:.1f}%"
        up = p >= 0
    else:
        pct, up = "—", True
    return {
        "current": current, "first": first_val, "change": change,
        "pct": pct, "up": up,
        "first_date": _fmt_date(entries[0]["submitted_at"]),
    }


def _savings_growth(entries: list) -> list[dict] | None:
    if len(entries) < 2:
        return None
    first, latest = entries[0], entries[-1]
    rate = latest["eur_to_gbp_rate"]

    def make_row(name, sym, key, currency):
        cur, prev = latest[key], first[key]
        chg = round(cur - prev, 2)
        p = round(chg / prev * 100, 1) if prev else None
        pct = f"{'+' if p and p >= 0 else ''}{p:.1f}%" if p is not None else "—"
        return {
            "name": name, "symbol": sym,
            "current": cur, "first": prev, "change": chg,
            "pct": pct, "up": chg >= 0,
            "gbp_current": cur if currency == "gbp" else round(cur * rate, 2),
        }

    rows = [
        make_row("Revolut savings (GBP)", "£", "revolut_savings_gbp", "gbp"),
        make_row("Zopa",                  "£", "zopa_gbp",            "gbp"),
        make_row("Revolut savings (EUR)", "€", "revolut_savings_eur", "eur"),
        make_row("Revolut car (EUR)",     "€", "revolut_car_eur",     "eur"),
        make_row("Emergency Fund (EUR)",  "€", "trade_republic_eur",  "eur"),
    ]

    cur_t  = round(latest["total_gbp"] - latest["freetrade_isa_gbp"], 2)
    prev_t = round(first["total_gbp"]  - first["freetrade_isa_gbp"],  2)
    chg_t  = round(cur_t - prev_t, 2)
    p_t    = round(chg_t / prev_t * 100, 1) if prev_t else None
    pct_t  = f"{'+' if p_t and p_t >= 0 else ''}{p_t:.1f}%" if p_t is not None else "—"
    rows.append({
        "name": "Total savings", "symbol": "£",
        "current": cur_t, "first": prev_t, "change": chg_t,
        "pct": pct_t, "up": chg_t >= 0,
        "gbp_current": cur_t, "is_total": True,
    })
    return rows


def _add_goal_etas(goals: list, entries: list) -> list:
    if not goals or len(entries) < 2:
        return goals
    from datetime import datetime
    dates = [datetime.strptime(e["submitted_at"][:10], "%Y-%m-%d") for e in entries]
    n = len(entries) - 1
    avg_days = (dates[-1] - dates[0]).days / n
    key_map = {
        "Emergency Fund":        "trade_republic_eur",
        "Revolut savings (GBP)": "revolut_savings_gbp",
        "Revolut savings (EUR)": "revolut_savings_eur",
    }
    for g in goals:
        if g["done"]:
            g["eta"] = "achieved"
            continue
        key = key_map.get(g["name"])
        if not key:
            g["eta"] = None
            continue
        avg_ch = (entries[-1][key] - entries[0][key]) / n
        if avg_ch <= 0:
            g["eta"] = "not on track"
            continue
        months = ((g["target"] - entries[-1][key]) / avg_ch * avg_days) / 30.44
        if months < 1:
            g["eta"] = "< 1 month"
        elif months < 24:
            g["eta"] = f"~{round(months)} months"
        else:
            g["eta"] = f"~{months / 12:.1f} years"
    return goals


def _build_chart_data(entries: list) -> dict:
    if not entries:
        return {}
    from datetime import datetime
    fmt   = lambda s: datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d %b '%y")
    short = lambda s: datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d %b")
    latest = entries[-1]
    r = latest["eur_to_gbp_rate"]

    result = {
        "dates":         [fmt(e["submitted_at"]) for e in entries],
        "revolut_gbp":   [e["revolut_savings_gbp"] for e in entries],
        "zopa":          [e["zopa_gbp"] for e in entries],
        "revolut_eur":   [round(e["revolut_savings_eur"] * e["eur_to_gbp_rate"], 2) for e in entries],
        "car_eur":       [round(e["revolut_car_eur"]     * e["eur_to_gbp_rate"], 2) for e in entries],
        "emergency":     [round(e["trade_republic_eur"]  * e["eur_to_gbp_rate"], 2) for e in entries],
        "savings_total": [round(e["total_gbp"] - e["freetrade_isa_gbp"], 2) for e in entries],
        "isa":           [e["freetrade_isa_gbp"] for e in entries],
        "total_gbp":     [e["total_gbp"] for e in entries],
        "ex_isa":        [round(e["total_gbp"] - e["freetrade_isa_gbp"], 2) for e in entries],
        "alloc_labels":  ["Revolut (GBP)", "Zopa", "Revolut sav. (EUR)", "Revolut car (EUR)", "Emergency Fund"],
        "alloc_values":  [
            latest["revolut_savings_gbp"],
            latest["zopa_gbp"],
            round(latest["revolut_savings_eur"] * r, 2),
            round(latest["revolut_car_eur"]     * r, 2),
            round(latest["trade_republic_eur"]  * r, 2),
        ],
    }

    if len(entries) >= 2:
        period_labels, period_short = [], []
        pd = {k: [] for k in ["revolut_gbp", "zopa", "revolut_eur", "car_eur", "emergency", "savings_total"]}
        for i in range(1, len(entries)):
            prev, curr = entries[i - 1], entries[i]
            rc, rp = curr["eur_to_gbp_rate"], prev["eur_to_gbp_rate"]
            d1, d2 = short(prev["submitted_at"]), short(curr["submitted_at"])
            period_labels.append(f"{d1} → {d2}")
            period_short.append(d2)
            pd["revolut_gbp"].append(round(curr["revolut_savings_gbp"] - prev["revolut_savings_gbp"], 2))
            pd["zopa"].append(round(curr["zopa_gbp"] - prev["zopa_gbp"], 2))
            pd["revolut_eur"].append(round(
                curr["revolut_savings_eur"] * rc - prev["revolut_savings_eur"] * rp, 2))
            pd["car_eur"].append(round(
                curr["revolut_car_eur"] * rc - prev["revolut_car_eur"] * rp, 2))
            pd["emergency"].append(round(
                curr["trade_republic_eur"] * rc - prev["trade_republic_eur"] * rp, 2))
            pd["savings_total"].append(round(
                (curr["total_gbp"] - curr["freetrade_isa_gbp"]) -
                (prev["total_gbp"] - prev["freetrade_isa_gbp"]), 2))
        result["period_labels"] = period_labels
        result["period_short"]  = period_short
        for k, v in pd.items():
            result[f"pd_{k}"] = v

        # Linear projection (3 future periods, avg-change extrapolation)
        from datetime import timedelta
        dates_dt = [datetime.strptime(e["submitted_at"][:10], "%Y-%m-%d") for e in entries]
        avg_days = round(sum((dates_dt[i] - dates_dt[i-1]).days for i in range(1, len(dates_dt))) / (len(entries) - 1))
        N_PROJ, n_hist = 3, len(entries)
        proj_dates = [(dates_dt[-1] + timedelta(days=avg_days*(i+1))).strftime("%d %b '%y") for i in range(N_PROJ)]
        result["dates_all"] = result["dates"] + proj_dates
        avg_ch = (result["savings_total"][-1] - result["savings_total"][0]) / (n_hist - 1)
        last_sv = result["savings_total"][-1]
        # Dataset: nulls for all but the last historical point, then projected values
        result["proj_savings_total"] = (
            [None] * (n_hist - 1) + [last_sv] +
            [round(last_sv + avg_ch * (i + 1), 2) for i in range(N_PROJ)]
        )

    return result


def _safe_float(val) -> float | None:
    try:
        return float(val) if val is not None else None
    except (ValueError, TypeError):
        return None


def _budget_data(entries: list) -> dict:
    from datetime import datetime
    take_home = _safe_float(os.getenv("MONTHLY_TAKE_HOME_GBP"))
    spending_budget = _safe_float(os.getenv("MONTHLY_SPENDING_BUDGET_GBP")) or 600.0

    result: dict = {
        "take_home": take_home,
        "spending_budget": spending_budget,
        "configured": bool(take_home and take_home > 0),
        "period_labels": [],
        "period_monthly_savings": [],
        "avg_monthly_savings": None,
    }

    if len(entries) < 2:
        return result

    periods = []
    for i in range(1, len(entries)):
        prev, curr = entries[i - 1], entries[i]
        d1 = datetime.strptime(prev["submitted_at"][:10], "%Y-%m-%d")
        d2 = datetime.strptime(curr["submitted_at"][:10], "%Y-%m-%d")
        days = max((d2 - d1).days, 1)
        ex_isa_curr = curr["total_gbp"] - curr["freetrade_isa_gbp"]
        ex_isa_prev = prev["total_gbp"] - prev["freetrade_isa_gbp"]
        savings_change = round(ex_isa_curr - ex_isa_prev, 2)
        monthly_savings = round(savings_change * 30 / days, 2)
        periods.append({"label": d2.strftime("%d %b '%y"), "monthly_savings": monthly_savings})

    avg = round(sum(p["monthly_savings"] for p in periods) / len(periods), 2)
    result["period_labels"] = [p["label"] for p in periods]
    result["period_monthly_savings"] = [p["monthly_savings"] for p in periods]
    result["avg_monthly_savings"] = avg

    if take_home and take_home > 0:
        fixed_costs = _safe_float(os.getenv("MONTHLY_FIXED_COSTS_GBP")) or 0.0
        implied_total = round(take_home - avg, 2)
        implied_disc = round(implied_total - fixed_costs, 2) if fixed_costs else None
        compare_to = implied_disc if implied_disc is not None else implied_total
        shortfall = round(compare_to - spending_budget, 2)
        rec = round((compare_to * 1.10) / 50) * 50
        savings_pct = round(avg / take_home * 100, 1)
        needs_pct   = round(fixed_costs / take_home * 100, 1) if fixed_costs else None
        wants_pct   = round(implied_disc / take_home * 100, 1) if implied_disc is not None else None
        result.update({
            "implied_total_spending": implied_total,
            "fixed_costs": fixed_costs if fixed_costs else None,
            "implied_discretionary": implied_disc,
            "budget_shortfall": shortfall,
            "has_shortfall": shortfall > 0,
            "surplus_amount": round(-shortfall, 2) if shortfall < 0 else 0,
            "savings_rate_pct": savings_pct,
            "needs_pct": needs_pct,
            "wants_pct": wants_pct,
            "recommended_budget": rec,
        })

    return result


def _since_first(entries: list) -> list[dict] | None:
    if len(entries) < 2:
        return None
    first, latest = entries[0], entries[-1]
    rate = latest["eur_to_gbp_rate"]

    def pct(cur, prev):
        if not prev:
            return None
        return round((cur - prev) / prev * 100, 1)

    def fmt(p):
        if p is None:
            return "—"
        sign = "+" if p >= 0 else ""
        return f"{sign}{p:.1f}%"

    rows = [
        ("Freetrade ISA",           "£", latest["freetrade_isa_gbp"],    first["freetrade_isa_gbp"]),
        ("Revolut savings (GBP)",   "£", latest["revolut_savings_gbp"],  first["revolut_savings_gbp"]),
        ("Zopa savings",            "£", latest["zopa_gbp"],             first["zopa_gbp"]),
        ("Revolut savings (EUR)",   "€", latest["revolut_savings_eur"],  first["revolut_savings_eur"]),
        ("Revolut car pot (EUR)",   "€", latest["revolut_car_eur"],      first["revolut_car_eur"]),
        ("Emergency fund (EUR)",    "€", latest["trade_republic_eur"],   first["trade_republic_eur"]),
        ("Total (GBP)",             "£", latest["total_gbp"],            first["total_gbp"]),
        ("Total excl. ISA (GBP)",   "£",
         round(latest["total_gbp"] - latest["freetrade_isa_gbp"], 2),
         round(first["total_gbp"]  - first["freetrade_isa_gbp"],  2)),
    ]

    result = []
    for name, sym, cur, prev in rows:
        p = pct(cur, prev)
        result.append({
            "name": name,
            "symbol": sym,
            "current": cur,
            "first": prev,
            "pct": fmt(p),
            "up": p is None or p >= 0,
        })
    return result


if __name__ == "__main__":
    init_db()
    app.run(debug=False, port=5000)
