import json
import os

CASHFLOW_PATH = os.path.join(os.path.dirname(__file__), "data", "cashflow.json")


def load_cashflow() -> dict:
    """Loads the static payday-split config. Returns an empty split if the
    file is missing so the Cash Flow tab degrades gracefully instead of
    erroring."""
    try:
        with open(CASHFLOW_PATH) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"income": [], "outflows": [], "total_in": 0, "total_out": 0}

    income = data.get("income", [])
    outflows = data.get("outflows", [])
    total_in = round(sum(i["amount"] for i in income), 2)
    total_out = round(sum(o["amount"] for o in outflows), 2)

    return {
        "income": income,
        "outflows": outflows,
        "total_in": total_in,
        "total_out": total_out,
        "gap": round(total_in - total_out, 2),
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


def build_sankey(cf: dict) -> dict:
    """Turns the loaded cash-flow config into Plotly-Sankey-ready node/link
    arrays: income sources -> a single "Income" merge node -> outflow
    buckets, with any bucket's own `children` forming a further level.
    Any IN/OUT gap becomes an explicit "Shortfall"/"Unallocated" node so the
    diagram always balances rather than silently drawing it wrong."""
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
        add_link(income_idx[i], income_node, n["amount"], _rgba(color, 0.35))

    for i, n in enumerate(outflows):
        children = n.get("children")
        leaf_color = SHORTFALL_RED if n.get("synthetic") else LEAF_COLORS[i % len(LEAF_COLORS)]
        node_color = NODE_GRAY if children else leaf_color
        out_idx = add_node(n["name"], node_color)
        add_link(income_node, out_idx, n["amount"], _rgba(leaf_color, 0.35))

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
