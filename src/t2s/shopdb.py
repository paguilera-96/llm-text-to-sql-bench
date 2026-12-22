"""A small, deterministic online-shop database with the traps real warehouses have.

Traps a model has to know about to answer correctly:
- cancelled orders are still in `orders` (status = 'cancelled');
- test accounts (customers.is_test = 1) place orders too;
- returns live in their own table and reduce revenue;
- prices are stored in cents; orders are in CHF or EUR (fixed rate in `fx_rates`);
- `order_items.unit_price_cents` is the price paid, which can differ from `products.list_price_cents`.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta

SCHEMA = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    country TEXT NOT NULL,            -- ISO-2: CH, FR, DE, IT
    signup_date TEXT NOT NULL,        -- YYYY-MM-DD
    is_test INTEGER NOT NULL          -- 1 = internal test account
);
CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,           -- coffee, tea, equipment, accessories
    list_price_cents INTEGER NOT NULL
);
CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    order_date TEXT NOT NULL,         -- YYYY-MM-DD
    status TEXT NOT NULL,             -- placed, shipped, delivered, cancelled
    currency TEXT NOT NULL            -- CHF or EUR
);
CREATE TABLE order_items (
    order_id INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL, -- price actually paid, in the order's currency
    PRIMARY KEY (order_id, product_id)
);
CREATE TABLE returns (
    return_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL,
    return_date TEXT NOT NULL
);
CREATE TABLE fx_rates (
    currency TEXT PRIMARY KEY,
    to_chf REAL NOT NULL              -- multiply an amount in this currency to get CHF
);
"""

DEFINITIONS = """
Business definitions (these are the official ones used in company reports):
- A "customer" means a real customer: exclude test accounts (customers.is_test = 1) everywhere.
- An "order" counts only if it was not cancelled (orders.status <> 'cancelled').
- "Revenue" is net revenue in CHF: sum of quantity * unit_price_cents over order items of counted
  orders, minus returned quantity * unit_price_cents, converted to CHF with fx_rates.to_chf and
  divided by 100. Round to 2 decimals.
- "Units sold" = ordered quantity of counted orders minus returned quantity.
- "Average order value" (AOV) = revenue / number of counted orders.
- Dates refer to orders.order_date unless the question says otherwise. "In 2025" means
  order_date between 2025-01-01 and 2025-12-31.
"""

# The definitions above, applied once in the database instead of in every query.
VIEWS = """
CREATE VIEW counted_orders AS          -- one row per official order: not cancelled, no test accounts
SELECT o.order_id, o.customer_id, c.country, o.order_date, o.currency
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status <> 'cancelled' AND c.is_test = 0;

CREATE VIEW sales_lines AS             -- one row per product in an official order, net of returns
SELECT o.order_id, o.customer_id, o.country, o.order_date, o.currency,
       p.product_id, p.name AS product, p.category,
       oi.quantity AS units_ordered,
       COALESCE(r.quantity, 0) AS units_returned,
       oi.quantity - COALESCE(r.quantity, 0) AS units_sold,
       (oi.quantity - COALESCE(r.quantity, 0)) * oi.unit_price_cents * fx.to_chf / 100.0 AS revenue_chf
FROM counted_orders o
JOIN order_items oi ON oi.order_id = o.order_id
JOIN products p ON p.product_id = oi.product_id
JOIN fx_rates fx ON fx.currency = o.currency
LEFT JOIN (SELECT order_id, product_id, SUM(quantity) AS quantity FROM returns GROUP BY order_id, product_id) r
  ON r.order_id = oi.order_id AND r.product_id = oi.product_id;
"""

PRODUCTS = [
    ("Espresso beans 1kg", "coffee", 3200), ("Filter beans 500g", "coffee", 1650),
    ("Decaf beans 500g", "coffee", 1700), ("Single-origin Ethiopia 250g", "coffee", 1400),
    ("Green tea 100g", "tea", 900), ("Earl Grey 100g", "tea", 850), ("Chai mix 200g", "tea", 1100),
    ("Espresso machine", "equipment", 49900), ("Burr grinder", "equipment", 18900),
    ("Pour-over kettle", "equipment", 6900), ("Milk jug", "accessories", 1900),
    ("Tamper", "accessories", 2900), ("Paper filters x100", "accessories", 650),
    ("Travel mug", "accessories", 2400),
]
FIRST = ["Ana", "Ben", "Chloé", "David", "Elena", "Felix", "Giulia", "Hugo", "Inès", "Jonas", "Klara", "Luca",
         "Marie", "Noah", "Olivia", "Paul", "Rosa", "Simon", "Tara", "Ugo", "Vera", "Wim", "Yara", "Zoé"]
LAST = ["Meier", "Rossi", "Dubois", "Schmid", "Bianchi", "Martin", "Keller", "Moreau", "Weber", "Ricci"]


def build(path: str = ":memory:", seed: int = 2026) -> sqlite3.Connection:
    rng = random.Random(seed)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA + VIEWS)
    con.executemany("INSERT INTO fx_rates VALUES (?,?)", [("CHF", 1.0), ("EUR", 0.94)])
    con.executemany("INSERT INTO products (name, category, list_price_cents) VALUES (?,?,?)", PRODUCTS)
    countries = ["CH"] * 5 + ["FR"] * 2 + ["DE"] * 2 + ["IT"]
    customers = []
    for cid in range(1, 241):
        is_test = 1 if cid % 40 == 0 else 0
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}" if not is_test else f"QA test {cid}"
        signup = date(2024, 1, 1) + timedelta(days=rng.randrange(0, 700))
        customers.append((cid, name, rng.choice(countries), signup.isoformat(), is_test))
    con.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", customers)
    oid, rid = 0, 0
    for cid, _, country, signup, is_test in customers:
        n_orders = rng.choice([0, 1, 1, 2, 2, 3, 4, 6]) + (5 if is_test else 0)
        for _ in range(n_orders):
            oid += 1
            start = date.fromisoformat(signup)
            d = start + timedelta(days=rng.randrange(0, max(1, (date(2026, 11, 30) - start).days)))
            status = rng.choices(["delivered", "shipped", "placed", "cancelled"], [70, 10, 8, 12])[0]
            cur = "CHF" if country == "CH" else "EUR"
            con.execute("INSERT INTO orders VALUES (?,?,?,?,?)", (oid, cid, d.isoformat(), status, cur))
            for pid in rng.sample(range(1, len(PRODUCTS) + 1), rng.choice([1, 1, 2, 2, 3])):
                qty = rng.choice([1, 1, 1, 2, 3])
                lp = PRODUCTS[pid - 1][2]
                paid = int(round(lp * rng.choice([1, 1, 1, 0.9, 0.8]) * (1 if cur == "CHF" else 1.06)))
                con.execute("INSERT INTO order_items VALUES (?,?,?,?)", (oid, pid, qty, paid))
                if status == "delivered" and rng.random() < 0.07:
                    rid += 1
                    con.execute("INSERT INTO returns VALUES (?,?,?,?,?)",
                                (rid, oid, pid, rng.randint(1, qty), (d + timedelta(days=rng.randint(5, 25))).isoformat()))
    con.commit()
    return con
