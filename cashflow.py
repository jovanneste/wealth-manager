import json
import os
import uuid
from datetime import datetime

CASHFLOW_PATH = os.path.join(os.path.dirname(__file__), "data", "cashflow.json")
SALARY_PATH = os.path.join(os.path.dirname(__file__), "data", "salary.json")


def _convert_amount(item: dict, rate: float) -> dict:
    """Shallow-copies an income/outflow entry with its amount (and any
    children's amounts) converted by `rate` — unless the item itself is
    already tagged "currency": "gbp", in which case it passes through
    unchanged. Defaults to "eur" for untagged items (the old behaviour)."""
    out = dict(item)
    if item.get("currency", "eur") != "gbp":
        out["amount"] = round(item["amount"] * rate, 2)
    if out.get("children"):
        out["children"] = [_convert_amount(c, rate) for c in out["children"]]
    return out


def _latest_month_income(rate: float) -> list[dict]:
    """Builds the Sankey's income side from the most recently logged month
    in data/salary.json (Jo + Kinga) instead of a static figure, since the
    actual amount varies month to month. Each person's amount is converted
    to £ via `rate` only if it was logged in EUR. A person logged at 0
    (not yet contributing) is left out so no empty node is drawn. A person
    whose income is broken down into named sources (e.g. Jo's "jo_sources":
    [{"name": "Valantic", ...}, {"name": "blueOASIS", ...}]) gets those as
    `children`, so the Sankey can show Valantic/blueOASIS -> Jo -> Income
    as an extra layer instead of one flat Jo number."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []

    monthly = data.get("monthly", [])
    if not monthly:
        return []
    latest = monthly[-1]

    result = []
    for key, name in (("jo", "Jo"), ("kinga", "Kinga")):
        sources = latest.get(f"{key}_sources")
        if sources:
            children = [
                {"name": s["name"], "amount": _income_to_gbp(s["amount"], s.get("currency", "eur"), rate)}
                for s in sources if s["amount"] > 0
            ]
            total = round(sum(c["amount"] for c in children), 2)
            if total > 0:
                result.append({"name": name, "amount": total, "children": children})
        else:
            amount = _income_to_gbp(latest.get(f"{key}_amount", 0), latest.get(f"{key}_currency", "eur"), rate)
            if amount > 0:
                result.append({"name": name, "amount": amount})
    return result


def load_cashflow(rate: float = 1.0) -> dict:
    """Loads the payday-split outflow config and pairs it with the latest
    logged month's actual income (see `_latest_month_income`), converting
    everything to £. Whatever's left after the fixed outflow buckets is
    real money being saved/invested even though it isn't earmarked to a
    specific account yet, so it's added as its own "Unallocated" bucket
    rather than vanishing into an unlabeled gap — that keeps the
    needs/wants/savings split honest. Returns an empty split if the
    config file is missing so the Cash Flow tab degrades gracefully
    instead of erroring."""
    try:
        with open(CASHFLOW_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"income": [], "outflows": [], "total_in": 0, "total_out": 0, "gap": 0}

    income = _latest_month_income(rate)
    outflows = [_convert_amount(o, rate) for o in data.get("outflows", [])]
    total_in = round(sum(i["amount"] for i in income), 2)
    total_out = round(sum(o["amount"] for o in outflows), 2)
    gap = round(total_in - total_out, 2)

    if gap > 0:
        outflows.append({"name": "Unallocated (savings/investing)", "amount": gap, "category": "savings"})
        total_out = total_in
        gap = 0

    return {
        "income": income,
        "outflows": outflows,
        "total_in": total_in,
        "total_out": total_out,
        "gap": gap,
    }


NODE_GRAY = "#94a3b8"
INCOME_DARK = "#14171f"
SHORTFALL_RED = "#fca5a5"
LEAF_COLORS = ["#2563eb", "#0891b2", "#059669", "#7c3aed", "#d97706",
               "#dc2626", "#65a30d", "#c026d3", "#0d9488", "#ca8a04", "#475569"]
CHILD_COLORS = ["#0891b2", "#94a3b8"]


def _rgba(hex_color: str, alpha: float) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


CATEGORY_COLORS = {"needs": "#2c2a26", "wants": "#e3672c", "savings": "#3c6e71"}
CATEGORY_LABELS = {"needs": "Needs", "wants": "Wants", "savings": "Savings"}


def build_sankey(cf: dict) -> dict:
    """Turns the loaded cash-flow config into Plotly-Sankey-ready node/link
    arrays: income sources -> a single "Income" merge node -> Needs/Wants/
    Savings -> individual outflow buckets, with any bucket's own `children`
    forming a further level — the same `children` mechanism also applies on
    the income side (e.g. Valantic/blueOASIS -> Jo -> Income), so a person's
    pay can be broken down by employer/source. The Needs/Wants/Savings
    split uses the same colors as the NWS bar elsewhere on the page, for
    consistency. Any IN/OUT gap becomes an explicit "Shortfall"/
    "Unallocated" node so the diagram always balances rather than silently
    drawing it wrong."""
    income = list(cf.get("income", []))
    outflows = list(cf.get("outflows", []))
    gap = cf.get("gap", 0)

    if gap < 0:
        income = income + [{"name": "Shortfall", "amount": -gap, "synthetic": True}]
    if gap > 0:
        outflows = outflows + [{"name": "Unallocated", "amount": gap, "synthetic": True}]

    labels, colors = [], []

    def add_node(name, color):
        labels.append(name)
        colors.append(color)
        return len(labels) - 1

    income_idx = [add_node(n["name"], SHORTFALL_RED if n.get("synthetic") else NODE_GRAY) for n in income]
    income_node = add_node("Income", INCOME_DARK)

    sources, targets, values, link_colors = [], [], [], []

    def add_link(s, t, v, color):
        sources.append(s)
        targets.append(t)
        values.append(v)
        link_colors.append(color)

    for i, n in enumerate(income):
        color = SHORTFALL_RED if n.get("synthetic") else NODE_GRAY
        children = n.get("children")
        if children:
            for j, c in enumerate(children):
                c_color = CHILD_COLORS[j % len(CHILD_COLORS)]
                c_idx = add_node(c["name"], c_color)
                add_link(c_idx, income_idx[i], c["amount"], _rgba(c_color, 0.35))
        add_link(income_idx[i], income_node, n["amount"], _rgba(color, 0.35))

    # Group outflows by category so the diagram shows Income splitting into
    # Needs/Wants/Savings before fanning out to individual buckets.
    by_category: dict[str, list[dict]] = {}
    for n in outflows:
        cat = n.get("category", "wants")
        if cat not in CATEGORY_LABELS:
            cat = "wants"
        by_category.setdefault(cat, []).append(n)

    for cat in ("needs", "wants", "savings"):
        bucket = by_category.get(cat)
        if not bucket:
            continue
        cat_color = CATEGORY_COLORS[cat]
        cat_total = sum(n["amount"] for n in bucket)
        cat_idx = add_node(CATEGORY_LABELS[cat], cat_color)
        add_link(income_node, cat_idx, cat_total, _rgba(cat_color, 0.35))

        for i, n in enumerate(bucket):
            children = n.get("children")
            leaf_color = SHORTFALL_RED if n.get("synthetic") else LEAF_COLORS[i % len(LEAF_COLORS)]
            node_color = NODE_GRAY if children else leaf_color
            out_idx = add_node(n["name"], node_color)
            add_link(cat_idx, out_idx, n["amount"], _rgba(leaf_color, 0.35))

            if children:
                for j, c in enumerate(children):
                    c_color = CHILD_COLORS[j % len(CHILD_COLORS)]
                    c_idx = add_node(c["name"], c_color)
                    add_link(out_idx, c_idx, c["amount"], _rgba(c_color, 0.35))

    return {
        "labels": labels,
        "colors": colors,
        "source": sources,
        "target": targets,
        "value": values,
        "link_colors": link_colors,
    }


def build_needs_wants_savings(cf: dict) -> dict | None:
    """Splits the outflow side into Needs / Wants / Savings, using each
    bucket's `category` field. A bucket that splits further (has `children`)
    is skipped in favour of categorizing its children directly, since those
    are the actual destinations. Any leaf without a `category` counts as
    "wants" — the safest default for an unclassified spend. Percentages are
    of total outflow, so they always sum to 100%."""
    outflows = cf.get("outflows", [])
    if not outflows:
        return None

    totals = {"needs": 0.0, "wants": 0.0, "savings": 0.0}
    for o in outflows:
        children = o.get("children")
        leaves = children if children else [o]
        for leaf in leaves:
            cat = leaf.get("category", "wants")
            if cat not in totals:
                cat = "wants"
            totals[cat] += leaf["amount"]

    total_out = sum(totals.values())
    if total_out <= 0:
        return None

    return {
        "needs_amt": round(totals["needs"], 2),
        "wants_amt": round(totals["wants"], 2),
        "savings_amt": round(totals["savings"], 2),
        "needs_pct": round(totals["needs"] / total_out * 100, 1),
        "wants_pct": round(totals["wants"] / total_out * 100, 1),
        "savings_pct": round(totals["savings"] / total_out * 100, 1),
    }


def _income_to_gbp(amount: float, currency: str, rate: float) -> float:
    """A person's monthly income can be logged in whichever currency they
    were actually paid in that month, so each entry carries its own
    currency rather than assuming EUR — only EUR amounts get the rate
    applied; GBP ones pass through unchanged."""
    return round(amount * rate, 2) if currency == "eur" else round(amount, 2)


def _person_month_gbp(entry: dict, person: str, rate: float) -> float:
    """A person's monthly total in £ — either the sum of their named
    sources (see `_latest_month_income`) if that month was logged with a
    breakdown, or their flat amount otherwise."""
    sources = entry.get(f"{person}_sources")
    if sources:
        return round(sum(_income_to_gbp(s["amount"], s.get("currency", "eur"), rate) for s in sources), 2)
    return _income_to_gbp(entry.get(f"{person}_amount", 0), entry.get(f"{person}_currency", "eur"), rate)


def load_salary(rate: float = 1.0) -> dict:
    """Loads the monthly net income log from data/salary.json — a plain
    month-by-month list the user edits by hand, same pattern as
    cashflow.json — split by person (Jo/Kinga), each converted to £ via
    `rate` if that month's entry was logged in EUR. Returns empty lists if
    the file is missing so the Overview chart degrades gracefully instead
    of erroring.

    A top-level "events" list (see `get_events`/`add_event`/`update_event`,
    editable from the dashboard itself) can mark a specific date with a
    short note — e.g. a new job starting — so the chart can draw a dashed
    reference line explaining why the bars jump. Only events whose month
    falls inside the chart's rolling 12-month window are returned, labeled
    the same way as the chart's own x-axis ("Feb '26") so the front end can
    match them up without doing its own date math."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"labels": [], "jo": [], "kinga": [], "events": []}

    monthly = data.get("monthly", [])
    monthly = monthly[-12:]  # always a rolling last-12-months window
    labels = [datetime.strptime(m["month"], "%Y-%m").strftime("%b '%y") for m in monthly]
    jo = [_person_month_gbp(m, "jo", rate) for m in monthly]
    kinga = [_person_month_gbp(m, "kinga", rate) for m in monthly]

    months_in_window = {m["month"] for m in monthly}
    events = [
        {
            "month_label": datetime.strptime(e["date"][:7], "%Y-%m").strftime("%b '%y"),
            "text": e["text"],
        }
        for e in data.get("events", [])
        if e["date"][:7] in months_in_window
    ]

    return {"labels": labels, "jo": jo, "kinga": kinga, "events": events}


def get_events() -> list[dict]:
    """All events (id, date, text) regardless of the chart's 12-month
    window, sorted by date — for the "+ Event" editor, which should be
    able to see and edit events outside the currently visible chart too."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return sorted(data.get("events", []), key=lambda e: e["date"])


def add_event(date: str, text: str) -> None:
    """Appends a new event (date as "YYYY-MM-DD") to data/salary.json."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"monthly": []}

    events = data.get("events", [])
    events.append({"id": uuid.uuid4().hex[:8], "date": date, "text": text})
    data["events"] = events

    os.makedirs(os.path.dirname(SALARY_PATH), exist_ok=True)
    with open(SALARY_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def update_event(event_id: str, date: str, text: str) -> None:
    """Updates an existing event in place by id; does nothing if the id
    isn't found (e.g. the page was open with stale data)."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return

    for e in data.get("events", []):
        if e.get("id") == event_id:
            e["date"] = date
            e["text"] = text
            break

    os.makedirs(os.path.dirname(SALARY_PATH), exist_ok=True)
    with open(SALARY_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def _merge_sources(existing: list[dict], updates: list[dict]) -> list[dict]:
    """Merges newly-submitted named sources into whatever's already on file
    for that month, by name — a source left out of this submission (e.g.
    only Valantic was filled in this month) keeps its last known value
    instead of being zeroed out."""
    merged = {s["name"]: dict(s) for s in existing}
    for u in updates:
        merged[u["name"]] = u
    return list(merged.values())


def upsert_salary(
    month: str,
    jo_amount: float | None = None,
    jo_currency: str | None = None,
    jo_sources: list[dict] | None = None,
    kinga_amount: float | None = None,
    kinga_currency: str | None = None,
) -> None:
    """Adds or updates one month's net income (month as "YYYY-MM") in
    data/salary.json, keeping the list sorted chronologically. Submitting
    the Add Entry form calls this — Jo's and Kinga's amounts are each
    optional and independent, since not every balance update lines up with
    a new income month for either person, and a month already on file keeps
    whichever side wasn't resubmitted. Jo's income can instead be given as
    `jo_sources` (named amounts, e.g. Valantic/blueOASIS) when it should be
    broken down by source rather than one flat figure — this replaces any
    flat jo_amount for that month, merging by name with sources already on
    file (see `_merge_sources`)."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"monthly": []}

    monthly = data.get("monthly", [])
    for m in monthly:
        if m["month"] == month:
            if jo_sources is not None:
                m["jo_sources"] = _merge_sources(m.get("jo_sources", []), jo_sources)
                m.pop("jo_amount", None)
                m.pop("jo_currency", None)
            elif jo_amount is not None:
                m["jo_amount"] = jo_amount
                m["jo_currency"] = jo_currency
                m.pop("jo_sources", None)
            if kinga_amount is not None:
                m["kinga_amount"] = kinga_amount
                m["kinga_currency"] = kinga_currency
            break
    else:
        new_month = {"month": month}
        if jo_sources is not None:
            new_month["jo_sources"] = jo_sources
        else:
            new_month["jo_amount"] = jo_amount if jo_amount is not None else 0
            new_month["jo_currency"] = jo_currency or "eur"
        new_month["kinga_amount"] = kinga_amount if kinga_amount is not None else 0
        new_month["kinga_currency"] = kinga_currency or "eur"
        monthly.append(new_month)
    monthly.sort(key=lambda m: m["month"])
    data["monthly"] = monthly

    os.makedirs(os.path.dirname(SALARY_PATH), exist_ok=True)
    with open(SALARY_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
