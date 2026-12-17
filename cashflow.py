import json
import os
import uuid
from datetime import datetime

import tax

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
    """Builds the Sankey's income side from the most recent month of real
    data. Jo's net comes from his actual payslips/invoices (tax tracker),
    broken down by source (valantic/blueOASIS) so the Sankey can show the
    source layer; one-off payments (e.g. the January leaving payout) are
    excluded so it reflects a typical month. Kinga's figure still comes from
    data/salary.json (her income isn't tracked via documents). A person at 0
    is left out so no empty node is drawn."""
    result = []

    month = tax.latest_income_month()
    if month:
        children = tax.jo_net_sources_for_month(month)
        total = round(sum(c["amount"] for c in children), 2)
        if total > 0:
            result.append({"name": "Jo", "amount": total, "children": children})

    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
        monthly = data.get("monthly", [])
    except (FileNotFoundError, json.JSONDecodeError):
        monthly = []
    if monthly:
        kinga = _person_month_gbp(monthly[-1], "kinga", rate)
        if kinga > 0:
            result.append({"name": "Kinga", "amount": kinga})

    return result


BASIS_MONTHS = {"latest": 1, "avg": 3, "typical": 6}
BASIS_LABELS = {"latest": "Latest month", "typical": "Typical month", "avg": "3-month average"}


def _kinga_recent(rate: float, n: int) -> list[float]:
    """Kinga's last `n` months with real (non-zero) income, in £."""
    try:
        with open(SALARY_PATH) as f:
            monthly = json.load(f).get("monthly", [])
    except (FileNotFoundError, json.JSONDecodeError):
        monthly = []
    vals = [_person_month_gbp(m, "kinga", rate) for m in monthly]
    return [v for v in vals if v > 0][-n:]


def _combine(values: list[float], basis: str) -> float:
    """Mean for the 3-month average, median for "typical" (so one odd month
    like a year-end payslip can't drag it), the single value for latest."""
    if not values:
        return 0.0
    if basis == "typical":
        s = sorted(values)
        mid = len(s) // 2
        return round(s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2, 2)
    return round(sum(values) / len(values), 2)


def income_for_basis(rate: float, basis: str = "latest") -> tuple[list[dict], float, list[str]]:
    """Income side of the cash-flow plan for a chosen basis — the latest
    month, the "typical" month (median of the last 6) or a 3-month average —
    plus the matching monthly tax set-aside and the months used. Jo is after
    the tax reserve (one-offs excluded), split by source; Kinga comes from
    data/salary.json. "latest" is identical to `_latest_month_income`."""
    n = BASIS_MONTHS.get(basis, 1)
    jo_months = sorted(tax.jo_net_by_month())[-n:]
    reserve_by_month = tax.set_aside_by_month()

    per_source: dict[str, list[float]] = {}
    for m in jo_months:
        for s in tax.jo_net_sources_for_month(m):
            per_source.setdefault(s["name"], [])
    for m in jo_months:
        got = {s["name"]: s["amount"] for s in tax.jo_net_sources_for_month(m)}
        for name in per_source:
            per_source[name].append(got.get(name, 0.0))

    children = [{"name": name, "amount": _combine(vals, basis)} for name, vals in per_source.items()]
    children = [c for c in children if c["amount"] > 0]
    result = []
    jo_total = round(sum(c["amount"] for c in children), 2)
    if jo_total > 0:
        result.append({"name": "Jo", "amount": jo_total, "children": children})
    kinga = _combine(_kinga_recent(rate, n), basis)
    if kinga > 0:
        result.append({"name": "Kinga", "amount": kinga})

    reserve = _combine([reserve_by_month.get(m, 0.0) for m in jo_months], basis)
    return result, reserve, jo_months


def load_cashflow(rate: float = 1.0, basis: str = "latest") -> dict:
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

    if basis not in BASIS_MONTHS:
        basis = "latest"
    if basis == "latest":
        income = _latest_month_income(rate)
        _, reserve, months = income_for_basis(rate, "latest")
    else:
        income, reserve, months = income_for_basis(rate, basis)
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
        "basis": basis,
        "basis_label": BASIS_LABELS[basis],
        "reserve": reserve,
        "months": months,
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

    labels, colors, node_cols = [], [], []

    def add_node(name, color, col):
        labels.append(name)
        colors.append(color)
        node_cols.append(col)
        return len(labels) - 1

    # Column layout (left -> right). Each person (Jo/Kinga) sits in the SAME
    # column regardless of whether their pay is broken down by source, so a
    # person with sources (Jo: valantic/blueOASIS) lines up with one who has
    # none (Kinga) instead of being pushed a column right. Columns are forced
    # via explicit node x/y below, because Plotly's 'snap' otherwise drops any
    # input-less node (Kinga) into the leftmost column with the raw sources.
    has_income_children = any(n.get("children") for n in income)
    has_outflow_children = any(n.get("children") for n in outflows)
    SOURCE_COL = 0
    PERSON_COL = 1 if has_income_children else 0
    INCOME_COL = PERSON_COL + 1
    CATEGORY_COL = INCOME_COL + 1
    LEAF_COL = CATEGORY_COL + 1
    CHILD_COL = LEAF_COL + 1
    MAX_COL = CHILD_COL if has_outflow_children else LEAF_COL

    income_idx = [add_node(n["name"], SHORTFALL_RED if n.get("synthetic") else NODE_GRAY, PERSON_COL) for n in income]
    income_node = add_node("Income", INCOME_DARK, INCOME_COL)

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
                c_idx = add_node(c["name"], c_color, SOURCE_COL)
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
        cat_idx = add_node(CATEGORY_LABELS[cat], cat_color, CATEGORY_COL)
        add_link(income_node, cat_idx, cat_total, _rgba(cat_color, 0.35))

        for i, n in enumerate(bucket):
            children = n.get("children")
            leaf_color = SHORTFALL_RED if n.get("synthetic") else LEAF_COLORS[i % len(LEAF_COLORS)]
            node_color = NODE_GRAY if children else leaf_color
            out_idx = add_node(n["name"], node_color, LEAF_COL)
            add_link(cat_idx, out_idx, n["amount"], _rgba(leaf_color, 0.35))

            if children:
                for j, c in enumerate(children):
                    c_color = CHILD_COLORS[j % len(CHILD_COLORS)]
                    c_idx = add_node(c["name"], c_color, CHILD_COL)
                    add_link(out_idx, c_idx, c["amount"], _rgba(c_color, 0.35))

    # Explicit node positions so the columns above are honoured. x is the
    # node's column (padded off the edges so labels aren't clipped); y spreads
    # the nodes evenly down each column. Plotly's 'snap' then keeps the columns
    # fixed and nudges y only to prevent overlaps.
    pad = 0.04
    span = 1.0 - 2 * pad
    node_x = [round(pad + (c / MAX_COL) * span, 4) for c in node_cols]
    per_col: dict[int, list[int]] = {}
    for idx, c in enumerate(node_cols):
        per_col.setdefault(c, []).append(idx)
    node_y = [0.5] * len(labels)
    for c, idxs in per_col.items():
        m = len(idxs)
        for k, idx in enumerate(idxs):
            node_y[idx] = round(pad + ((k + 0.5) / m) * span, 4)

    return {
        "labels": labels,
        "colors": colors,
        "x": node_x,
        "y": node_y,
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
    """Monthly net income for the Overview chart, split Jo/Kinga, in £, over a
    rolling last-12-months window.

    Jo's bars come from his real payslips/invoices (the tax tracker's net
    figures — bank transfer, meal card excluded, one-offs skipped), so the
    chart reflects what actually landed rather than hand-entered guesses. For
    any month with no logged payment (e.g. before the tracker started) it
    falls back to Jo's figure in data/salary.json. Kinga's income isn't
    document-tracked, so hers always comes from data/salary.json.

    A top-level "events" list (see `get_events`/`add_event`/`update_event`)
    marks a date with a short note so the chart can draw a dashed reference
    line; only events inside the window are returned, labelled like the x-axis
    ("Feb '26") so the front end can match them without date math."""
    try:
        with open(SALARY_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"monthly": [], "events": []}

    salary_months = data.get("monthly", [])
    kinga_by_month = {m["month"]: _person_month_gbp(m, "kinga", rate) for m in salary_months}

    jo_real = tax.jo_net_by_month()  # {YYYY-MM: £ after-tax}, one-offs excluded

    # Only months with real income: a logged payslip/invoice (jo_real, which
    # includes a one-off-only month at £0) or actual Kinga income. This drops
    # empty/stale salary.json months and never fabricates a future month (e.g.
    # the current month before its payslip is in). Jo comes only from real
    # payslips/invoices, not stale manual data.
    income_months = set(jo_real) | {m for m, v in kinga_by_month.items() if v > 0}
    latest = max(jo_real) if jo_real else None
    all_months = sorted(income_months)
    if latest:
        all_months = [m for m in all_months if m <= latest]
    window = all_months[-12:]

    labels = [datetime.strptime(m, "%Y-%m").strftime("%b '%y") for m in window]
    jo = [jo_real.get(m, 0.0) for m in window]
    kinga = [kinga_by_month.get(m, 0.0) for m in window]

    window_set = set(window)
    events = [
        {
            "month_label": datetime.strptime(e["date"][:7], "%Y-%m").strftime("%b '%y"),
            "text": e["text"],
        }
        for e in data.get("events", [])
        if e["date"][:7] in window_set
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
