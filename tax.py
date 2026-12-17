"""Income & tax tracker: assigns every payment/invoice to a tax period and
works out how much to set aside for tax on the untaxed (freelance / not
withheld) income. All the rules here come from Jo's own spec and live in
data/tax_settings.json so they stay editable — this module applies them,
it is not tax advice.

Periods:
  - Portugal's tax year is the calendar year  -> "PT-YYYY"
  - UK Self Assessment years run 6 Apr -> 5 Apr -> "UK-YYYY/YY"
  - The switch happens on the configured UK residence date: anything paid
    before it is Portuguese, anything on/after is UK (the 2026/27 UK year
    is a split year, so only the UK part lands in "UK-2026/27").
"""
import json
import os
import uuid
from datetime import date, datetime

SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "data", "tax_settings.json")
PAYMENTS_PATH = os.path.join(os.path.dirname(__file__), "data", "payments.json")
TODOS_PATH = os.path.join(os.path.dirname(__file__), "data", "tax_todos.json")

# A deadline this many days out (or less) is flagged "soon".
SOON_DAYS = 45

_DEFAULTS = {
    "eur_per_gbp": 1.15,
    "uk_residence_date": "2027-01-01",
    "ani_warning_threshold": 98000,
    "set_aside_rates": {
        "pt_freelance": 0.20,
        "uk_split_freelance": 0.30,
        "uk_split_freelance_high": 0.40,
        "uk_split_freelance_high_threshold": 43700,
        "uk_split_valantic_employment": 0.25,
        "uk_full_freelance_first_years": 0.50,
        "uk_full_freelance_later": 0.40,
        "uk_full_first_years_until": "2029-04-06",
    },
}


def load_settings() -> dict:
    try:
        with open(SETTINGS_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(_DEFAULTS)
    merged = dict(_DEFAULTS)
    merged.update(data)
    rates = dict(_DEFAULTS["set_aside_rates"])
    rates.update(data.get("set_aside_rates", {}))
    merged["set_aside_rates"] = rates
    return merged


def save_settings(eur_per_gbp: float | None = None, rates: dict | None = None) -> None:
    """Updates the editable assumptions in data/tax_settings.json, keeping
    every other key. Changing the exchange rate stamps today's date so the
    page can show how old the rate is."""
    try:
        with open(SETTINGS_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    if eur_per_gbp is not None and eur_per_gbp > 0:
        if round(eur_per_gbp, 4) != round(float(data.get("eur_per_gbp", 0)), 4):
            data["eur_per_gbp_updated"] = date.today().isoformat()
        data["eur_per_gbp"] = round(eur_per_gbp, 4)
    if rates:
        current = data.setdefault("set_aside_rates", {})
        for k, v in rates.items():
            if v is not None and 0 <= v <= 1:
                current[k] = round(v, 4)
    with open(SETTINGS_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def _d(value) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(value[:10], "%Y-%m-%d").date()


def uk_tax_year(d: date) -> str:
    """UK Self Assessment year label for a date: the year runs 6 Apr -> 5 Apr,
    so 2027-01-15 is 2026/27 and 2027-05-01 is 2027/28."""
    if (d.month, d.day) >= (4, 6):
        start = d.year
    else:
        start = d.year - 1
    return f"UK-{start}/{str(start + 1)[2:]}"


def assign_period(payment_date, uk_residence_date=None) -> str:
    """PT-YYYY before the UK residence date, UK-YYYY/YY on or after it."""
    d = _d(payment_date)
    res = _d(uk_residence_date) if uk_residence_date else _d(load_settings()["uk_residence_date"])
    if d < res:
        return f"PT-{d.year}"
    return uk_tax_year(d)


def is_uk_period(period: str) -> bool:
    return period.startswith("UK-")


def set_aside(payment: dict, period: str, settings: dict) -> float:
    """How much of this payment to park for tax. Payroll-withheld income
    (PT valantic payslips, UK PAYE) is already taxed -> 0. Untaxed income
    (freelance invoices, and valantic once it stops withholding for the UK)
    gets a cautious percentage of gross."""
    # Income that already had tax taken off before it reached Jo (a net
    # payout, PT payroll, UK PAYE) needs nothing set aside.
    if payment.get("already_taxed"):
        return 0.0

    rates = settings["set_aside_rates"]
    ptype = payment.get("type")
    source = (payment.get("source") or "").lower()
    # Set-aside is held in £ like everything else on the dashboard, so apply
    # the rate to the GBP-converted gross, not the native EUR figure.
    gross = to_gbp(_gross_native(payment), payment.get("currency", "gbp"),
                   settings["eur_per_gbp"])

    if ptype == "employment":
        if not is_uk_period(period):
            return 0.0  # PT payroll already withholds IRS + SS
        if "valantic" in source:
            return round(gross * rates["uk_split_valantic_employment"], 2)
        return 0.0  # UK PAYE (NatWest) withholds at source

    # freelance
    if not is_uk_period(period):
        return round(gross * rates["pt_freelance"], 2)
    if period == "UK-2026/27":
        return round(gross * rates["uk_split_freelance"], 2)
    # first full year 2027/28 and the next -> higher buffer, then settle lower
    cutoff = _d(rates["uk_full_first_years_until"])
    if _d(payment["date"]) < cutoff:
        return round(gross * rates["uk_full_freelance_first_years"], 2)
    return round(gross * rates["uk_full_freelance_later"], 2)


def _gross_native(payment: dict) -> float:
    return float(payment.get("gross") or 0.0)


def to_gbp(amount: float, currency: str, eur_per_gbp: float) -> float:
    if (currency or "gbp").lower() == "eur":
        return round(amount / eur_per_gbp, 2)
    return round(amount, 2)


def load_payments() -> list[dict]:
    try:
        with open(PAYMENTS_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return data.get("payments", []) if isinstance(data, dict) else data


def enrich(payments: list[dict], settings: dict | None = None) -> list[dict]:
    """Returns each payment with derived period, gross_gbp and set_aside added,
    sorted by date."""
    s = settings or load_settings()
    rate = s["eur_per_gbp"]
    res = s["uk_residence_date"]
    out = []
    for p in payments:
        period = assign_period(p["date"], res)
        row = dict(p)
        row["period"] = period
        row["gross_gbp"] = to_gbp(_gross_native(p), p.get("currency", "gbp"), rate)
        row["set_aside"] = set_aside(p, period, s)
        out.append(row)
    out.sort(key=lambda r: r["date"])
    return out


def _load_todos_raw() -> dict:
    try:
        with open(TODOS_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"todos": []}


def _save_todos(data: dict) -> None:
    os.makedirs(os.path.dirname(TODOS_PATH), exist_ok=True)
    with open(TODOS_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def load_todos(today: date | None = None) -> list[dict]:
    """Admin/deadline to-dos with a derived `status` (done / overdue / soon /
    upcoming) and `days_until`, sorted with the most urgent open item first and
    completed items last."""
    today = today or date.today()
    todos = _load_todos_raw().get("todos", [])
    out = []
    for t in todos:
        row = dict(t)
        try:
            due = datetime.strptime(t["date"][:10], "%Y-%m-%d").date()
            days = (due - today).days
        except (KeyError, ValueError):
            due, days = None, None
        row["days_until"] = days
        if t.get("done"):
            row["status"] = "done"
        elif days is None:
            row["status"] = "upcoming"
        elif days < 0:
            row["status"] = "overdue"
        elif days <= SOON_DAYS:
            row["status"] = "soon"
        else:
            row["status"] = "upcoming"
        out.append(row)

    rank = {"overdue": 0, "soon": 1, "upcoming": 2, "done": 3}
    out.sort(key=lambda r: (rank[r["status"]], r.get("date", "9999")))
    return out


def toggle_todo(todo_id: str) -> None:
    data = _load_todos_raw()
    for t in data.get("todos", []):
        if t.get("id") == todo_id:
            t["done"] = not t.get("done", False)
            break
    _save_todos(data)


def add_todo(due_date: str, text: str, due_label: str = "") -> None:
    data = _load_todos_raw()
    data.setdefault("todos", []).append({
        "id": uuid.uuid4().hex[:8],
        "date": due_date,
        "due_label": due_label or due_date,
        "text": text,
        "done": False,
    })
    _save_todos(data)


def delete_todo(todo_id: str) -> None:
    data = _load_todos_raw()
    data["todos"] = [t for t in data.get("todos", []) if t.get("id") != todo_id]
    _save_todos(data)


def monthly_income(payments: list[dict], settings: dict | None = None) -> dict:
    """Income per calendar month, split by source, all in £ — for the stacked
    bar chart on the Tax tab. Bars show GROSS by source; `net_total` is the
    total net AFTER the tax reserve each month (net_paid − set_aside, meal card
    excluded) — i.e. what's genuinely Jo's to keep once tax is parked — drawn as
    an overlaid line so the gross→keep gap (deductions + reserve) is visible.
    Also returns the fractional bar index where the UK residence date falls, so
    the chart can draw a dashed divider between the Portuguese and UK months
    (null if it's outside the range)."""
    s = settings or load_settings()
    rate = s["eur_per_gbp"]
    rows = enrich(payments, s)
    if not rows:
        return {"labels": [], "series": [], "net_total": [], "residence_marker": None,
                "residence_date": s["uk_residence_date"]}

    months = sorted({r["date"][:7] for r in rows})
    sources: list[str] = []
    for r in rows:
        if r["source"] not in sources:
            sources.append(r["source"])

    grid = {src: {m: 0.0 for m in months} for src in sources}
    net_grid = {m: 0.0 for m in months}
    for r in rows:
        grid[r["source"]][r["date"][:7]] += r["gross_gbp"]
        net_grid[r["date"][:7]] += _net_after_reserve(r, rate)

    labels = [datetime.strptime(m, "%Y-%m").strftime("%b '%y") for m in months]
    series = [{"source": src, "values": [round(grid[src][m], 2) for m in months]}
              for src in sources]
    net_total = [round(net_grid[m], 2) for m in months]

    res_month = _d(s["uk_residence_date"]).strftime("%Y-%m")
    marker = None
    for i, m in enumerate(months):
        if m >= res_month:
            marker = i - 0.5
            break

    return {"labels": labels, "series": series, "net_total": net_total,
            "residence_marker": marker, "residence_date": s["uk_residence_date"]}


def monthly_breakdown(payments: list[dict], settings: dict | None = None) -> list[dict]:
    """Per calendar month (newest first): net received and how much to set
    aside that month — so "this month I need to park £X" is answerable at a
    glance. All £."""
    s = settings or load_settings()
    rate = s["eur_per_gbp"]
    rows = enrich(payments, s)
    months: dict[str, dict] = {}
    for r in rows:
        key = r["date"][:7]
        m = months.setdefault(key, {
            "month": key,
            "month_label": datetime.strptime(key, "%Y-%m").strftime("%b '%y"),
            "period": r["period"],
            "gross_gbp": 0.0,
            "net_gbp": 0.0,
            "set_aside": 0.0,
        })
        cur = (r.get("currency") or "gbp").lower()
        m["gross_gbp"] += r["gross_gbp"]
        m["net_gbp"] += to_gbp(float(r.get("net_paid") or 0.0), cur, rate)
        m["set_aside"] += r["set_aside"]

    for m in months.values():
        for k in ("gross_gbp", "net_gbp", "set_aside"):
            m[k] = round(m[k], 2)

    return sorted(months.values(), key=lambda m: m["month"], reverse=True)


def _net_after_reserve(row: dict, rate: float) -> float:
    """What's genuinely Jo's after tax on this payment: the bank transfer
    (meal card excluded) minus the tax set-aside. For payroll-taxed income
    (valantic) the reserve is 0, so this is just the net paid; for freelance
    (no withholding) it strips out the ~20% that must go to tax later."""
    net = to_gbp(float(row.get("net_paid") or 0.0), row.get("currency", "gbp"), rate)
    return round(net - float(row.get("set_aside") or 0.0), 2)


def jo_net_by_month(exclude_one_offs: bool = True, settings: dict | None = None) -> dict[str, float]:
    """Jo's after-tax income (net received minus tax set-aside, £) per calendar
    month from the real payslips/invoices — for feeding the Overview net chart
    and Cash Flow instead of hand-entered figures. One-offs (e.g. the January
    leaving payout) are skipped by default so they don't distort a 'typical
    month'."""
    s = settings or load_settings()
    rate = s["eur_per_gbp"]
    out: dict[str, float] = {}
    for r in enrich(load_payments(), s):
        month = r["date"][:7]
        out.setdefault(month, 0.0)  # a month with any payment counts as "has data"
        if exclude_one_offs and r.get("one_off"):
            continue
        out[month] += _net_after_reserve(r, rate)
    return {k: round(v, 2) for k, v in out.items()}


def jo_net_sources_for_month(month: str, exclude_one_offs: bool = True,
                             settings: dict | None = None) -> list[dict]:
    """Jo's after-tax income (net minus tax reserve) for one YYYY-MM, broken
    down by source (valantic / blueOASIS / …) in £ — so the Cash Flow Sankey
    can show the source layer."""
    s = settings or load_settings()
    rate = s["eur_per_gbp"]
    by_source: dict[str, float] = {}
    for r in enrich(load_payments(), s):
        if r["date"][:7] != month:
            continue
        if exclude_one_offs and r.get("one_off"):
            continue
        src = r.get("source", "?")
        by_source[src] = by_source.get(src, 0.0) + _net_after_reserve(r, rate)
    return [{"name": k, "amount": round(v, 2)} for k, v in by_source.items() if v > 0]


def set_aside_by_month(settings: dict | None = None) -> dict[str, float]:
    """Tax set-aside per calendar month {YYYY-MM: £}, across all payments."""
    out: dict[str, float] = {}
    for r in enrich(load_payments(), settings or load_settings()):
        m = r["date"][:7]
        out[m] = round(out.get(m, 0.0) + r["set_aside"], 2)
    return out


def latest_income_month(exclude_one_offs: bool = True) -> str | None:
    """The most recent YYYY-MM that has (non-one-off) income logged."""
    months = [p["date"][:7] for p in load_payments()
              if not (exclude_one_offs and p.get("one_off"))]
    return max(months) if months else None


def period_totals(payments: list[dict], settings: dict | None = None) -> list[dict]:
    """Aggregates enriched payments by tax period, newest period first."""
    s = settings or load_settings()
    rows = enrich(payments, s)
    periods: dict[str, dict] = {}
    for r in rows:
        p = periods.setdefault(r["period"], {
            "period": r["period"],
            "country": "UK" if is_uk_period(r["period"]) else "PT",
            "gross_native_eur": 0.0,
            "gross_gbp": 0.0,
            "tax_withheld": 0.0,
            "social_security_or_ni": 0.0,
            "net_paid": 0.0,
            "meal_card": 0.0,
            "set_aside": 0.0,
            "tax_withheld_gbp": 0.0,
            "social_security_gbp": 0.0,
            "other_gbp": 0.0,
            "net_gbp": 0.0,
            "count": 0,
            "sources": {},
        })
        cur = (r.get("currency") or "gbp").lower()
        if cur == "eur":
            p["gross_native_eur"] += _gross_native(r)
        p["gross_gbp"] += r["gross_gbp"]
        p["tax_withheld"] += float(r.get("tax_withheld") or 0.0)
        p["social_security_or_ni"] += float(r.get("social_security_or_ni") or 0.0)
        p["net_paid"] += float(r.get("net_paid") or 0.0)
        p["meal_card"] += float(r.get("meal_card") or 0.0)
        p["set_aside"] += r["set_aside"]
        # GBP-converted slices of gross, for the "where it goes" breakdown bar
        p["tax_withheld_gbp"] += to_gbp(float(r.get("tax_withheld") or 0.0), cur, s["eur_per_gbp"])
        p["social_security_gbp"] += to_gbp(float(r.get("social_security_or_ni") or 0.0), cur, s["eur_per_gbp"])
        p["other_gbp"] += to_gbp(float(r.get("other_deductions") or 0.0), cur, s["eur_per_gbp"])
        p["net_gbp"] += to_gbp(float(r.get("net_paid") or 0.0), cur, s["eur_per_gbp"])
        p["count"] += 1
        src = p["sources"].setdefault(r.get("source", "?"), {"gross_gbp": 0.0, "set_aside": 0.0, "count": 0})
        src["gross_gbp"] += r["gross_gbp"]
        src["set_aside"] += r["set_aside"]
        src["count"] += 1

    for p in periods.values():
        # Of what hit the bank, the part that's genuinely Jo's to spend once
        # the tax reserve is parked.
        p["keep_gbp"] = round(p["net_gbp"] - p["set_aside"], 2)
        for k in ("gross_native_eur", "gross_gbp", "tax_withheld",
                  "social_security_or_ni", "net_paid", "meal_card", "set_aside",
                  "tax_withheld_gbp", "social_security_gbp", "other_gbp", "net_gbp"):
            p[k] = round(p[k], 2)

    # UK tax years sort after PT years; within each, by the starting year.
    def sort_key(p):
        return (1 if p["country"] == "UK" else 0, p["period"])

    return sorted(periods.values(), key=sort_key, reverse=True)


def yearly_totals(payments: list[dict], settings: dict | None = None) -> list[dict]:
    """Totals all income by CALENDAR year (not tax period), newest year first.
    Shows gross, the deductions taken out of it, the net that actually hit the
    bank, and the tax reserve set aside — all GBP-converted. Includes one-off
    payments (e.g. the Jan leaving payout), since this is total money received
    for the year, not a typical-month view."""
    s = settings or load_settings()
    rows = enrich(payments, s)
    years: dict[str, dict] = {}
    for r in rows:
        year = str(_d(r["date"]).year)
        y = years.setdefault(year, {
            "year": year,
            "gross_gbp": 0.0,
            "tax_withheld_gbp": 0.0,
            "social_security_gbp": 0.0,
            "other_gbp": 0.0,
            "net_gbp": 0.0,
            "set_aside": 0.0,
            "count": 0,
        })
        cur = (r.get("currency") or "gbp").lower()
        rate = s["eur_per_gbp"]
        y["gross_gbp"] += r["gross_gbp"]
        y["tax_withheld_gbp"] += to_gbp(float(r.get("tax_withheld") or 0.0), cur, rate)
        y["social_security_gbp"] += to_gbp(float(r.get("social_security_or_ni") or 0.0), cur, rate)
        y["other_gbp"] += to_gbp(float(r.get("other_deductions") or 0.0), cur, rate)
        y["net_gbp"] += to_gbp(float(r.get("net_paid") or 0.0), cur, rate)
        y["set_aside"] += r["set_aside"]
        y["count"] += 1

    for y in years.values():
        # What's genuinely Jo's once the tax reserve is parked.
        y["keep_gbp"] = round(y["net_gbp"] - y["set_aside"], 2)
        for k in ("gross_gbp", "tax_withheld_gbp", "social_security_gbp",
                  "other_gbp", "net_gbp", "set_aside"):
            y[k] = round(y[k], 2)

    return sorted(years.values(), key=lambda y: y["year"], reverse=True)
