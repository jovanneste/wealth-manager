import os
from flask import Flask, render_template, request, flash, redirect, url_for, send_from_directory
from dotenv import load_dotenv
from db import init_db, insert_entry, get_all_entries, get_last_two_entries
from currency import get_eur_to_gbp, compute_total_gbp
from report import build_report_html
from email_utils import send_report
import json
from goals import get_goals
from cashflow import (
    load_cashflow, build_sankey, build_needs_wants_savings, load_salary,
    upsert_salary, get_events, add_event, update_event,
)
from isa_history import load_isa_history
from tax import load_payments, load_settings, enrich, period_totals, monthly_income

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-change-me")


@app.before_request
def setup():
    init_db()


# Browsers (Safari especially) auto-request these at the site root regardless
# of the <link> tags, and fall back to an ugly monogram if they 404.
@app.route("/favicon.ico")
def favicon_ico():
    return send_from_directory("static", "favicon.ico", mimetype="image/x-icon")


@app.route("/favicon.svg")
def favicon_svg():
    return send_from_directory("static", "favicon.svg", mimetype="image/svg+xml")


@app.route("/apple-touch-icon.png")
def apple_touch_icon():
    return send_from_directory("static", "apple-touch-icon.png", mimetype="image/png")


@app.route("/apple-touch-icon-precomposed.png")
def apple_touch_icon_precomposed():
    return send_from_directory("static", "apple-touch-icon.png", mimetype="image/png")


@app.route("/")
def dashboard():
    entries = list(get_all_entries())
    first_date = _fmt_date(entries[0]["submitted_at"]) if entries else None
    # Everything displays in £ now, including the EUR-denominated Cash Flow
    # plan and salary log — converted at the latest entry's rate so it's
    # consistent with the rest of the app (no extra live FX call needed).
    rate = entries[-1]["eur_to_gbp_rate"] if entries else get_eur_to_gbp()
    cf = load_cashflow(rate)

    return render_template("dashboard.html",
        entries=reversed(entries),
        entry_count=len(entries),
        first_date=first_date,
        overview=_overview_summary(entries),
        goals=get_goals(entries[-1], rate) if entries else None,
        since_first=_since_first(entries),
        retired_accounts=_retired_accounts(entries),
        chart_data_json=json.dumps(_build_chart_data(entries)),
        cashflow=cf,
        cashflow_json=json.dumps(cf),
        sankey_json=json.dumps(build_sankey(cf)),
        nws=build_needs_wants_savings(cf),
        salary=load_salary(rate),
        salary_json=json.dumps(load_salary(rate)),
        events=get_events(),
        tax_settings=load_settings(),
        tax_payments=enrich(load_payments()),
        tax_periods=period_totals(load_payments()),
        tax_monthly_json=json.dumps(monthly_income(load_payments())),
        active_tab=request.args.get("tab", "overview"),
    )


@app.route("/history")
def history_redirect():
    return redirect(url_for("dashboard"))


@app.route("/events/add", methods=["POST"])
def events_add():
    date = request.form.get("date", "").strip()
    text = request.form.get("text", "").strip()
    if not date or not text:
        flash("An event needs both a date and a description.", "error")
        return redirect(url_for("dashboard"))
    add_event(date, text)
    return redirect(url_for("dashboard"))


@app.route("/events/edit", methods=["POST"])
def events_edit():
    event_id = request.form.get("id", "").strip()
    date = request.form.get("date", "").strip()
    text = request.form.get("text", "").strip()
    if not event_id or not date or not text:
        flash("An event needs both a date and a description.", "error")
        return redirect(url_for("dashboard"))
    update_event(event_id, date, text)
    return redirect(url_for("dashboard"))


@app.route("/submit", methods=["POST"])
def submit():
    try:
        form = {
            "freetrade_isa_gbp": float(request.form["freetrade_isa_gbp"]),
            "revolut_savings_gbp": float(request.form["revolut_savings_gbp"]),
            "kinga_spring_gbp": float(request.form["kinga_spring_gbp"]),
            "tembo_savings_gbp": float(request.form["tembo_savings_gbp"]),
            "santander_gbp": float(request.form["santander_gbp"]),
            # All EUR accounts are closed, and Zopa is closed too — kept at
            # 0 so old rows' columns stay meaningful without a schema rewrite.
            "revolut_savings_eur": 0.0,
            "revolut_car_eur": 0.0,
            "trade_republic_eur": 0.0,
            "zopa_gbp": 0.0,
        }
    except (KeyError, ValueError):
        flash("All fields are required and must be numbers.", "error")
        return redirect(url_for("dashboard", tab="add"))

    # Still needed for the salary/Cash Flow EUR->GBP conversion (Jo's
    # Valantic/blueOASIS pay is still in EUR) even though the personal
    # savings accounts tracked here are all GBP now.
    rate = get_eur_to_gbp()
    form["eur_to_gbp_rate"] = rate
    form["total_gbp"] = compute_total_gbp(form, rate)

    insert_entry(form)

    # Monthly net income is optional on every submission. Jo's pay is
    # broken down by source (Valantic, blueOASIS) so the Cash Flow Sankey
    # can show each employer feeding into Jo before Jo feeds into Income;
    # Kinga's stays a single flat amount. Any field left blank keeps
    # whatever's already on file for that source/person this month.
    jo_source_fields = [
        ("Valantic", "monthly_net_income_valantic"),
        ("blueOASIS", "monthly_net_income_blueoasis"),
    ]
    jo_sources = []
    for name, field in jo_source_fields:
        raw = request.form.get(field, "").strip()
        if raw:
            try:
                jo_sources.append({
                    "name": name,
                    "amount": float(raw),
                    "currency": request.form.get(f"{field}_currency", "eur"),
                })
            except ValueError:
                pass

    kinga_raw = request.form.get("monthly_net_salary_kinga", "").strip()
    kinga_amount = None
    if kinga_raw:
        try:
            kinga_amount = float(kinga_raw)
        except ValueError:
            pass

    if jo_sources or kinga_amount is not None:
        from datetime import datetime
        upsert_salary(
            datetime.now().strftime("%Y-%m"),
            jo_sources=jo_sources or None,
            kinga_amount=kinga_amount,
            kinga_currency=request.form.get("monthly_net_salary_kinga_currency", "eur") if kinga_amount is not None else None,
        )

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

    return redirect(url_for("dashboard", tab="add"))


def _fmt_date(date_str: str) -> str:
    from datetime import datetime
    return datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%d %b %Y")


def _overview_summary(entries: list) -> dict | None:
    if not entries:
        return None
    latest = entries[-1]
    prev = entries[-2] if len(entries) >= 2 else None
    change = round(latest["total_gbp"] - prev["total_gbp"], 2) if prev else None
    if prev and prev["total_gbp"]:
        p = round(change / prev["total_gbp"] * 100, 1)
        pct = f"{'+' if p >= 0 else ''}{p:.1f}%"
        up = p >= 0
    else:
        pct, up = "—", True
    return {
        "current": latest["total_gbp"],
        "change": change,
        "pct": pct,
        "up": up,
        "count": len(entries),
        "first_date": _fmt_date(entries[0]["submitted_at"]),
        "last_date": _fmt_date(latest["submitted_at"]),
    }


def _build_chart_data(entries: list) -> dict:
    if not entries:
        return {}
    from datetime import datetime
    fmt   = lambda s: datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d %b '%y")
    short = lambda s: datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d %b")
    latest = entries[-1]

    result = {
        "dates":         [fmt(e["submitted_at"]) for e in entries],
        "revolut_gbp":   [e["revolut_savings_gbp"] for e in entries],
        "kinga_spring":  [e["kinga_spring_gbp"] for e in entries],
        "tembo":         [e["tembo_savings_gbp"] for e in entries],
        "santander":     [e["santander_gbp"] for e in entries],
        "savings_total": [round(e["total_gbp"] - e["freetrade_isa_gbp"], 2) for e in entries],
        "isa":           [e["freetrade_isa_gbp"] for e in entries],
        "total_gbp":     [e["total_gbp"] for e in entries],
        "ex_isa":        [round(e["total_gbp"] - e["freetrade_isa_gbp"], 2) for e in entries],
        "alloc_labels":  ["Jo's Spring", "Kinga's Spring", "Tembo", "Santander"],
        "alloc_values":  [
            latest["revolut_savings_gbp"],
            latest["kinga_spring_gbp"],
            latest["tembo_savings_gbp"],
            latest["santander_gbp"],
        ],
    }

    # Freetrade ISA chart can stretch beyond the tracked entries in either
    # direction, using hand-maintained history (data/isa_history.json) —
    # only ISA, since the other accounts genuinely didn't exist that far
    # back and we won't fabricate numbers for them. History dated before
    # the first real entry is prepended, and dated after the last real
    # entry is appended (e.g. a quick "current value" check between full
    # logging sessions); anything that falls inside the tracked range is
    # dropped so the real logged value always wins for that period.
    isa_hist = sorted(load_isa_history(), key=lambda h: h["date"])
    first_entry_date = entries[0]["submitted_at"][:10]
    last_entry_date = entries[-1]["submitted_at"][:10]
    pre = [h for h in isa_hist if h["date"] < first_entry_date]
    post = [h for h in isa_hist if h["date"] > last_entry_date]
    result["isa_dates_all"] = [fmt(h["date"]) for h in pre] + result["dates"] + [fmt(h["date"]) for h in post]
    result["isa_all"] = [h["value"] for h in pre] + result["isa"] + [h["value"] for h in post]

    if len(entries) >= 2:
        period_labels, period_short = [], []
        pd = {k: [] for k in ["revolut_gbp", "kinga_spring", "tembo", "santander", "savings_total"]}
        for i in range(1, len(entries)):
            prev, curr = entries[i - 1], entries[i]
            d1, d2 = short(prev["submitted_at"]), short(curr["submitted_at"])
            period_labels.append(f"{d1} → {d2}")
            period_short.append(d2)
            pd["revolut_gbp"].append(round(curr["revolut_savings_gbp"] - prev["revolut_savings_gbp"], 2))
            pd["kinga_spring"].append(round(curr["kinga_spring_gbp"] - prev["kinga_spring_gbp"], 2))
            pd["tembo"].append(round(curr["tembo_savings_gbp"] - prev["tembo_savings_gbp"], 2))
            pd["santander"].append(round(curr["santander_gbp"] - prev["santander_gbp"], 2))
            pd["savings_total"].append(round(
                (curr["total_gbp"] - curr["freetrade_isa_gbp"]) -
                (prev["total_gbp"] - prev["freetrade_isa_gbp"]), 2))
        result["period_labels"] = period_labels
        result["period_short"]  = period_short
        for k, v in pd.items():
            result[f"pd_{k}"] = v

        # 12-month-ahead projection of savings (excl. ISA — ISA is
        # market-driven, so it can't be projected this way). Two lines:
        # "old pace" is the average over your whole tracked history, "new
        # pace" is the average over just the last few entries — so a real
        # change in how much you're putting away each month (e.g. a pay
        # rise) shows up as the two lines visibly diverging.
        from datetime import timedelta
        dates_dt = [datetime.strptime(e["submitted_at"][:10], "%Y-%m-%d") for e in entries]
        n_hist = len(entries)
        sv = result["savings_total"]
        last_date, last_sv = dates_dt[-1], sv[-1]

        months_full = (dates_dt[-1] - dates_dt[0]).days / 30.44
        avg_old = (sv[-1] - sv[0]) / months_full if months_full else 0

        recent_n = min(3, n_hist - 1)
        months_recent = (dates_dt[-1] - dates_dt[-1 - recent_n]).days / 30.44
        avg_recent = (sv[-1] - sv[-1 - recent_n]) / months_recent if months_recent else avg_old

        N_PROJ = 12
        proj_labels = [(last_date + timedelta(days=30.44 * (i + 1))).strftime("%b '%y") for i in range(N_PROJ)]
        result["dates_all"] = result["dates"] + proj_labels
        result["proj_old"]    = [None] * (n_hist - 1) + [last_sv] + [round(last_sv + avg_old * (i + 1), 2) for i in range(N_PROJ)]
        result["proj_recent"] = [None] * (n_hist - 1) + [last_sv] + [round(last_sv + avg_recent * (i + 1), 2) for i in range(N_PROJ)]
        result["avg_old_monthly"] = round(avg_old, 2)
        result["avg_recent_monthly"] = round(avg_recent, 2)

    return result


def _since_first(entries: list) -> list[dict] | None:
    if len(entries) < 2:
        return None
    first, latest = entries[0], entries[-1]

    from datetime import datetime
    d1 = datetime.strptime(first["submitted_at"][:10], "%Y-%m-%d")
    d2 = datetime.strptime(latest["submitted_at"][:10], "%Y-%m-%d")
    months_elapsed = (d2 - d1).days / 30.44

    def pct(cur, prev):
        if not prev:
            return None
        return round((cur - prev) / prev * 100, 1)

    def fmt(p):
        if p is None:
            return "—"
        sign = "+" if p >= 0 else ""
        return f"{sign}{p:.1f}%"

    def fmt_monthly(p):
        if p is None or not months_elapsed:
            return "—"
        return fmt(round(p / months_elapsed, 1))

    # series: the D.* key in _build_chart_data holding this account's own
    # history, for the Accounts list's expandable mini-chart.
    rows = [
        ("Freetrade ISA",           "£", latest["freetrade_isa_gbp"],    first["freetrade_isa_gbp"],    "isa"),
        ("Jo's Spring",             "£", latest["revolut_savings_gbp"],  first["revolut_savings_gbp"],  "revolut_gbp"),
        ("Kinga's Spring",          "£", latest["kinga_spring_gbp"],     first["kinga_spring_gbp"],      "kinga_spring"),
        ("Tembo (emergency fund)",  "£", latest["tembo_savings_gbp"],    first["tembo_savings_gbp"],     "tembo"),
        ("Santander",               "£", latest["santander_gbp"],       first["santander_gbp"],          "santander"),
        ("Total (GBP)",             "£", latest["total_gbp"],            first["total_gbp"],            None),
        ("Total excl. ISA (GBP)",   "£",
         round(latest["total_gbp"] - latest["freetrade_isa_gbp"], 2),
         round(first["total_gbp"]  - first["freetrade_isa_gbp"],  2),            None),
    ]

    result = []
    for name, sym, cur, prev, series in rows:
        p = pct(cur, prev)
        result.append({
            "name": name,
            "symbol": sym,
            "current": cur,
            "first": prev,
            "pct": fmt(p),
            "avg_monthly_pct": fmt_monthly(p),
            "up": p is None or p >= 0,
            "series": series,
        })
    return result


def _retired_accounts(entries: list) -> list[dict] | None:
    """Last known balance of each closed account, so old money isn't
    forgotten just because the field dropped off the live form."""
    defs = [
        ("Revolut savings pot", "revolut_savings_eur", "€", True),
        ("Revolut car pot", "revolut_car_eur", "€", True),
        ("Trade Republic emergency fund", "trade_republic_eur", "€", True),
        ("Zopa savings", "zopa_gbp", "£", False),
    ]

    result = []
    for name, field, symbol, is_eur in defs:
        last = None
        for e in entries:
            if e[field]:
                last = e
        if last is None:
            continue
        row = {
            "name": name,
            "symbol": symbol,
            "amount": last[field],
            "date": last["submitted_at"][:10],
        }
        if is_eur:
            row["gbp"] = round(last[field] * last["eur_to_gbp_rate"], 2)
        result.append(row)

    return result or None


if __name__ == "__main__":
    init_db()
    app.run(debug=False, port=5000)
