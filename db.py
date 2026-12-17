import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "wealth.db")


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submitted_at TEXT NOT NULL DEFAULT (datetime('now')),
                freetrade_isa_gbp REAL NOT NULL,
                revolut_savings_eur REAL NOT NULL,
                revolut_car_eur REAL NOT NULL,
                revolut_savings_gbp REAL NOT NULL,
                trade_republic_eur REAL NOT NULL,
                zopa_gbp REAL NOT NULL,
                eur_to_gbp_rate REAL NOT NULL,
                total_gbp REAL NOT NULL
            )
        """)
        # All EUR accounts (Revolut savings/car pots, Trade Republic) closed
        # when Jo moved to the UK — their balances stay frozen in old rows
        # as a historical record. The emergency fund now lives in Tembo
        # Savings (GBP), tracked in this new column going forward.
        cols = [row["name"] for row in conn.execute("PRAGMA table_info(entries)")]
        if "tembo_savings_gbp" not in cols:
            conn.execute("ALTER TABLE entries ADD COLUMN tembo_savings_gbp REAL NOT NULL DEFAULT 0")
        if "santander_gbp" not in cols:
            conn.execute("ALTER TABLE entries ADD COLUMN santander_gbp REAL NOT NULL DEFAULT 0")
        # revolut_savings_gbp is now Jo's Spring specifically — Kinga gets
        # her own Spring balance tracked separately here.
        if "kinga_spring_gbp" not in cols:
            conn.execute("ALTER TABLE entries ADD COLUMN kinga_spring_gbp REAL NOT NULL DEFAULT 0")


def insert_entry(data: dict) -> int:
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO entries (
                freetrade_isa_gbp, revolut_savings_eur, revolut_car_eur,
                revolut_savings_gbp, trade_republic_eur, zopa_gbp,
                tembo_savings_gbp, santander_gbp, kinga_spring_gbp,
                eur_to_gbp_rate, total_gbp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data["freetrade_isa_gbp"],
            data["revolut_savings_eur"],
            data["revolut_car_eur"],
            data["revolut_savings_gbp"],
            data["trade_republic_eur"],
            data["zopa_gbp"],
            data["tembo_savings_gbp"],
            data["santander_gbp"],
            data["kinga_spring_gbp"],
            data["eur_to_gbp_rate"],
            data["total_gbp"],
        ))
        return cur.lastrowid


def get_all_entries():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM entries ORDER BY submitted_at ASC"
        ).fetchall()


def get_last_two_entries():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM entries ORDER BY submitted_at DESC LIMIT 2"
        ).fetchall()
