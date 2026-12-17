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
from tax import (
    load_payments, load_settings, enrich, period_totals, monthly_income,
    monthly_breakdown, yearly_totals, load_todos, toggle_todo, add_todo, delete_todo,
    save_settings,
)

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


@app.template_filter("gbp")
def gbp_filter(value, decimals: int = 0) -> str:
    """£1,234 (or −£1,234), whole pounds unless decimals is given."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    text = f"£{abs(v):,.{decimals}f}"
    return ("−" + text) if v < 0 and round(abs(v), decimals) else text


@app.template_filter("longdate")
def longdate_filter(value: str) -> str:
    """'2027-01-01' -> '1 January 2027'."""
    from datetime import datetime
    try:
        d = datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except ValueError:
        return str(value)
    return f"{d.day} {d.strftime('%B %Y')}"


@app.template_filter("monthname")
def monthname_filter(value: str) -> str:
    """'2026-11' -> 'November'."""
    from datetime import datetime
    try:
        return datetime.strptime(str(value)[:7], "%Y-%m").strftime("%B")
    except ValueError:
        return str(value)


# Old tab names (from redirects and bookmarks) -> new page ids.
PAGE_ALIASES = {"overview": "overview", "cashflow": "cashflow", "tax": "tax",
                "goals": "goals", "records": "records", "entries": "records", "add": "records"}


@app.route("/")
def dashboard():
    basis = request.args.get("basis", "latest")
    return render_template("ember.html", **_ember_context(basis),
                           start_page=PAGE_ALIASES.get(request.args.get("tab", ""), "overview"))


def _ember_context(basis: str) -> dict:
    """Everything the Atelier-style pages need, from the real data."""
    from datetime import date, datetime
    entries = list(get_all_entries())
    rate = entries[-1]["eur_to_gbp_rate"] if entries else get_eur_to_gbp()
    cf = load_cashflow(rate, basis=basis)
    settings = load_settings()
    payments = load_payments()
    enriched = enrich(payments, settings)
    periods = period_totals(payments, settings)
    monthly_rows = monthly_breakdown(payments, settings)
    yearly = sorted(yearly_totals(payments, settings), key=lambda y: y["year"])
    chart = _build_chart_data(entries)
    since = _since_first(entries) or []
    latest = entries[-1] if entries else None

    # Cash-flow plan, grouped. The auto "Unallocated" bucket is what's left
    # over, so it's shown as "Left over" rather than as a savings pot.
    buckets = {"needs": [], "wants": [], "savings": []}
    left_over = cf["gap"]
    for o in cf["outflows"]:
        if o["name"].startswith("Unallocated"):
            left_over = o["amount"]
            continue
        buckets.setdefault(o.get("category", "wants"), []).append(o)
    committed = round(sum(o["amount"] for b in buckets.values() for o in b), 2)
    sources = []
    for i in cf["income"]:
        if i.get("children"):
            sources += [{"k": f"{i['name']} · {c['name']}", "v": c["amount"]} for c in i["children"]]
        else:
            sources.append({"k": i["name"], "v": i["amount"]})
    month = {
        "in_after": cf["total_in"],
        "reserve": cf["reserve"],
        "to_bank": round(cf["total_in"] + cf["reserve"], 2),
        "committed": committed,
        "left": round(cf["total_in"] - committed, 2),
        "label": datetime.strptime(cf["months"][-1], "%Y-%m").strftime("%B %Y") if cf["months"] else "",
    }

    # Which months are backed by a real PDF, which were copied forward.
    month_status: dict[str, set] = {}
    for p in enriched:
        month_status.setdefault(p["date"][:7], set()).add("est" if p.get("estimated") else "real")
    ledger = [dict(r, status=("real" if month_status.get(r["month"]) == {"real"} else
                              "est" if month_status.get(r["month"]) == {"est"} else "mixed"))
              for r in monthly_rows]

    current_period = periods[0] if periods else None
    for p in periods:
        if p["period"] == f"PT-{date.today().year}":
            current_period = p

    rate_updated = settings.get("eur_per_gbp_updated")
    rate_age_days = (date.today() - datetime.strptime(rate_updated, "%Y-%m-%d").date()).days if rate_updated else None

    alloc = []
    if latest:
        alloc = [
            {"k": "Freetrade ISA", "v": latest["freetrade_isa_gbp"]},
            {"k": "Tembo emergency fund", "v": latest["tembo_savings_gbp"]},
            {"k": "Jo's Spring", "v": latest["revolut_savings_gbp"]},
            {"k": "Kinga's Spring", "v": latest["kinga_spring_gbp"]},
            {"k": "Santander saver", "v": latest["santander_gbp"]},
        ]
        alloc = sorted([a for a in alloc if a["v"]], key=lambda a: -a["v"])

    accounts = [dict(r, values=chart.get(r["series"], [])) for r in since if r["series"]]
    accounts.sort(key=lambda a: -a["current"])

    payload = {
        "wealth": {"dates": chart.get("dates", []), "total": chart.get("total_gbp", []), "ex_isa": chart.get("ex_isa", [])},
        "years": yearly,
        "flow": {"sources": sources, "buckets": {k: round(sum(o["amount"] for o in v), 2) for k, v in buckets.items()},
                 "left": month["left"], "total_in": cf["total_in"]},
        "taxMonthly": monthly_income(payments, settings),
        "periods": periods,
        "projection": {k: chart.get(k) for k in ("dates_all", "savings_total", "proj_old", "proj_recent", "avg_old_monthly", "avg_recent_monthly")},
    }

    return {
        "entries": list(reversed(entries)),
        "entry_count": len(entries),
        "overview": _overview_summary(entries),
        "goals": get_goals(latest, rate) if latest else None,
        "since_first": since,
        "retired_accounts": _retired_accounts(entries),
        "alloc": alloc,
        "alloc_total": round(sum(a["v"] for a in alloc), 2),
        "accounts": accounts,
        "cf": cf,
        "buckets": buckets,
        "sources": sources,
        "month": month,
        "basis_options": [("latest", "Latest month"), ("typical", "Typical month"), ("avg", "3-month average")],
        "years": yearly,
        "periods": periods,
        "current_period": current_period,
        "ledger": ledger,
        "latest_row": monthly_rows[0] if monthly_rows else None,
        "todos": load_todos(),
        "settings": settings,
        "rate_age_days": rate_age_days,
        "saving_pace": chart.get("avg_recent_monthly"),
        "ember_json": json.dumps(payload),
    }


@app.route("/settings", methods=["POST"])
def settings_update():
    def num(field, scale=1.0):
        raw = request.form.get(field, "").strip().replace("%", "")
        try:
            return float(raw) / scale if raw else None
        except ValueError:
            return None
    rate = num("eur_per_gbp")
    rates = {"pt_freelance": num("pt_freelance", 100), "uk_split_freelance": num("uk_split_freelance", 100)}
    if rate is not None and not (0.5 <= rate <= 3):
        flash("The exchange rate should be euros per pound, for example 1.20.", "error")
        return redirect(url_for("dashboard", _anchor="tax"))
    save_settings(eur_per_gbp=rate, rates=rates)
    flash("Assumptions updated. Every figure has been recalculated.", "success")
    return redirect(url_for("dashboard", _anchor="tax"))


@app.route("/classic")
def classic_dashboard():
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
        tax_monthly_rows=monthly_breakdown(load_payments()),
        tax_yearly=yearly_totals(load_payments()),
        tax_todos=load_todos(),
        active_tab=request.args.get("tab", "overview"),
    )


@app.route("/history")
def history_redirect():
    return redirect(url_for("dashboard"))


@app.route("/todos/toggle", methods=["POST"])
def todos_toggle():
    todo_id = request.form.get("id", "").strip()
    if todo_id:
        toggle_todo(todo_id)
    return redirect(url_for("dashboard", tab="tax"))


@app.route("/todos/add", methods=["POST"])
def todos_add():
    due_date = request.form.get("date", "").strip()
    text = request.form.get("text", "").strip()
    if not due_date or not text:
        flash("A to-do needs both a date and a description.", "error")
        return redirect(url_for("dashboard", tab="tax"))
    add_todo(due_date, text)
    return redirect(url_for("dashboard", tab="tax"))


@app.route("/todos/delete", methods=["POST"])
def todos_delete():
    todo_id = request.form.get("id", "").strip()
    if todo_id:
        delete_todo(todo_id)
    return redirect(url_for("dashboard", tab="tax"))


@app.route("/events/add", methods=["POST"])
def events_add():
    date = request.form.get("date", "").strip()
    text = request.form.get("text", "").strip()
    if not date or not text:
        flash("An event needs both a date and a description.", "error")
        return redirect(url_for("dashboard", tab="records"))
    add_event(date, text)
    return redirect(url_for("dashboard", tab="records"))


@app.route("/events/edit", methods=["POST"])
def events_edit():
    event_id = request.form.get("id", "").strip()
    date = request.form.get("date", "").strip()
    text = request.form.get("text", "").strip()
    if not event_id or not date or not text:
        flash("An event needs both a date and a description.", "error")
        return redirect(url_for("dashboard", tab="records"))
    update_event(event_id, date, text)
    return redirect(url_for("dashboard", tab="records"))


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
