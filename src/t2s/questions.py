"""Benchmark questions with gold SQL (question set v2).

`definitions=True` marks questions whose correct answer depends on the business
definitions (net revenue, counted orders, real customers). In the "schema only"
condition the model is not told those definitions, which is the point: it measures
how much a written definitions layer changes the answer.

v2 (21 Dec 2026): explicit questions now say "test accounts included" and "of any status"
wherever the gold query counts them. In v1 the definitions ("exclude test accounts
everywhere") made some explicit questions ambiguous, and a model that followed the
definitions was wrongly marked as failing.
"""

from __future__ import annotations

from dataclasses import dataclass

COUNTED = """counted AS (
  SELECT o.* FROM orders o JOIN customers c ON c.customer_id = o.customer_id
  WHERE o.status <> 'cancelled' AND c.is_test = 0)"""
ITEMS = """items AS (
  SELECT oi.order_id, oi.product_id, oi.quantity - COALESCE(r.q, 0) AS net_qty, oi.unit_price_cents
  FROM order_items oi
  LEFT JOIN (SELECT order_id, product_id, SUM(quantity) q FROM returns GROUP BY order_id, product_id) r
    ON r.order_id = oi.order_id AND r.product_id = oi.product_id)"""
REV = "ROUND(SUM(i.net_qty * i.unit_price_cents * fx.to_chf) / 100.0, 2)"
BASE = f"WITH {COUNTED}, {ITEMS}"
JOIN = "FROM counted o JOIN items i ON i.order_id = o.order_id JOIN fx_rates fx ON fx.currency = o.currency"


@dataclass(frozen=True)
class Q:
    id: str
    category: str
    question: str
    gold: str
    ordered: bool = False
    definitions: bool = False


QUESTIONS: list[Q] = [
    # --- lookups and simple aggregates: wording is explicit, no business definitions needed
    Q("q01", "lookup", "How many products are in the 'equipment' category?",
      "SELECT COUNT(*) FROM products WHERE category = 'equipment'"),
    Q("q02", "lookup", "List the names of the products in the tea category, in alphabetical order.",
      "SELECT name FROM products WHERE category = 'tea' ORDER BY name", ordered=True),
    Q("q03", "lookup", "How many internal test accounts are there?",
      "SELECT COUNT(*) FROM customers WHERE is_test = 1"),
    Q("q04", "lookup", "Which country has the most customer accounts, counting test accounts too?",
      "SELECT country FROM customers GROUP BY country ORDER BY COUNT(*) DESC LIMIT 1"),
    Q("q05", "lookup", "How many rows in the orders table have status 'cancelled', test accounts included?",
      "SELECT COUNT(*) FROM orders WHERE status = 'cancelled'"),
    Q("q06", "lookup", "What is the list price of the Burr grinder, in CHF?",
      "SELECT list_price_cents / 100.0 FROM products WHERE name = 'Burr grinder'"),
    # --- joins
    Q("q07", "join", "How many orders, of any status and including test accounts, were placed by customers in Italy?",
      "SELECT COUNT(*) FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE c.country = 'IT'"),
    Q("q08", "join", "For each product category, how many rows are there in order_items (all orders of any status, test accounts included)?",
      "SELECT p.category, COUNT(*) FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
      "GROUP BY p.category"),
    Q("q09", "join", "Which product has the highest total ordered quantity across all rows of order_items "
      "(ignoring order status, returns and test accounts)? Give its name.",
      "SELECT p.name FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
      "GROUP BY p.product_id ORDER BY SUM(oi.quantity) DESC LIMIT 1"),
    Q("q10", "join", "How many distinct customer accounts, test accounts included, have at least one row in the orders table, of any status?",
      "SELECT COUNT(DISTINCT customer_id) FROM orders"),
    Q("q11", "join", "Which 3 customer_ids have the most rows in the orders table, counting every status and "
      "test accounts too? Break ties by the lower customer_id first. Return the ids in rank order.",
      "SELECT customer_id FROM orders GROUP BY customer_id ORDER BY COUNT(*) DESC, customer_id LIMIT 3",
      ordered=True),
    # --- time
    Q("q12", "time", "How many rows in the orders table, of any status and including test accounts, have an "
      "order_date in March 2026?",
      "SELECT COUNT(*) FROM orders WHERE order_date BETWEEN '2026-03-01' AND '2026-03-31'"),
    Q("q13", "time", "For each year, how many rows are in the orders table, of any status and including test "
      "accounts? Return year and count, ordered by year.",
      "SELECT strftime('%Y', order_date), COUNT(*) FROM orders GROUP BY 1 ORDER BY 1", ordered=True),
    Q("q14", "time", "Which month of 2025, as YYYY-MM, has the most rows in the orders table, of any status and "
      "including test accounts?",
      "SELECT strftime('%Y-%m', order_date) m FROM orders WHERE order_date LIKE '2025-%' "
      "GROUP BY m ORDER BY COUNT(*) DESC LIMIT 1"),
    Q("q15", "time", "How many customer accounts, test accounts included, signed up in 2025?",
      "SELECT COUNT(*) FROM customers WHERE signup_date BETWEEN '2025-01-01' AND '2025-12-31'"),
    # --- business questions: the answer depends on the official definitions
    Q("q16", "business", "What was the total revenue in 2025?",
      f"{BASE} SELECT {REV} {JOIN} WHERE o.order_date BETWEEN '2025-01-01' AND '2025-12-31'", definitions=True),
    Q("q17", "business", "How many orders were there in 2025?",
      f"WITH {COUNTED} SELECT COUNT(*) FROM counted WHERE order_date BETWEEN '2025-01-01' AND '2025-12-31'",
      definitions=True),
    Q("q18", "business", "How many customers placed an order in 2026?",
      f"WITH {COUNTED} SELECT COUNT(DISTINCT customer_id) FROM counted WHERE order_date >= '2026-01-01'",
      definitions=True),
    Q("q19", "business", "What was revenue by customer country in 2025? Return country and revenue, highest first.",
      f"{BASE} SELECT c.country, {REV} {JOIN} JOIN customers c ON c.customer_id = o.customer_id "
      "WHERE o.order_date BETWEEN '2025-01-01' AND '2025-12-31' GROUP BY c.country ORDER BY 2 DESC",
      ordered=True, definitions=True),
    Q("q20", "business", "What was the average order value in 2025?",
      f"{BASE} SELECT ROUND(SUM(i.net_qty * i.unit_price_cents * fx.to_chf) / 100.0 / COUNT(DISTINCT o.order_id), 2) "
      f"{JOIN} WHERE o.order_date BETWEEN '2025-01-01' AND '2025-12-31'", definitions=True),
    Q("q21", "business", "How many units of 'Espresso beans 1kg' have been sold in total?",
      f"{BASE} SELECT SUM(i.net_qty) FROM counted o JOIN items i ON i.order_id = o.order_id "
      "JOIN products p ON p.product_id = i.product_id WHERE p.name = 'Espresso beans 1kg'", definitions=True),
    Q("q22", "business", "Which product category has the highest revenue in 2026?",
      f"{BASE} SELECT p.category {JOIN} JOIN products p ON p.product_id = i.product_id "
      "WHERE o.order_date >= '2026-01-01' GROUP BY p.category ORDER BY SUM(i.net_qty * i.unit_price_cents * fx.to_chf) "
      "DESC LIMIT 1", definitions=True),
    Q("q23", "business", "What percentage of 2025 revenue came from the equipment category? One decimal.",
      f"{BASE} SELECT ROUND(100.0 * SUM(CASE WHEN p.category = 'equipment' THEN i.net_qty * i.unit_price_cents "
      f"* fx.to_chf END) / SUM(i.net_qty * i.unit_price_cents * fx.to_chf), 1) {JOIN} "
      "JOIN products p ON p.product_id = i.product_id WHERE o.order_date BETWEEN '2025-01-01' AND '2025-12-31'",
      definitions=True),
    Q("q24", "business", "How many customers have placed more than 3 orders?",
      f"WITH {COUNTED} SELECT COUNT(*) FROM (SELECT customer_id FROM counted GROUP BY customer_id "
      "HAVING COUNT(*) > 3)", definitions=True),
    Q("q25", "business", "For each product category, what percentage of the units ordered were returned? "
      "Return category and percentage with one decimal, highest first.",
      f"WITH {COUNTED} SELECT p.category, ROUND(100.0 * COALESCE(SUM(r.q), 0) / SUM(oi.quantity), 1) pct "
      "FROM counted o JOIN order_items oi ON oi.order_id = o.order_id JOIN products p ON p.product_id = oi.product_id "
      "LEFT JOIN (SELECT order_id, product_id, SUM(quantity) q FROM returns GROUP BY order_id, product_id) r "
      "ON r.order_id = oi.order_id AND r.product_id = oi.product_id GROUP BY p.category ORDER BY pct DESC",
      ordered=True, definitions=True),
    Q("q26", "business", "Who are the top 5 customers by revenue of all time? Return customer_id and revenue, "
      "highest first.",
      f"{BASE} SELECT o.customer_id, {REV} {JOIN} GROUP BY o.customer_id ORDER BY 2 DESC LIMIT 5",
      ordered=True, definitions=True),
    Q("q27", "business", "How much revenue in 2025 came from orders paid in EUR?",
      f"{BASE} SELECT {REV} {JOIN} WHERE o.currency = 'EUR' AND o.order_date BETWEEN '2025-01-01' AND '2025-12-31'",
      definitions=True),
    Q("q28", "business", "What was revenue per month in 2026? Return month as YYYY-MM and revenue, in month order.",
      f"{BASE} SELECT strftime('%Y-%m', o.order_date) m, {REV} {JOIN} WHERE o.order_date >= '2026-01-01' "
      "GROUP BY m ORDER BY m", ordered=True, definitions=True),
    Q("q29", "business", "How many orders were cancelled in 2025?",
      "SELECT COUNT(*) FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE o.status = 'cancelled' "
      "AND c.is_test = 0 AND o.order_date BETWEEN '2025-01-01' AND '2025-12-31'", definitions=True),
    Q("q30", "business", "Among customers with at least 3 orders, which customer_id has the highest average "
      "order value?",
      f"{BASE} SELECT o.customer_id {JOIN} GROUP BY o.customer_id HAVING COUNT(DISTINCT o.order_id) >= 3 "
      "ORDER BY SUM(i.net_qty * i.unit_price_cents * fx.to_chf) / COUNT(DISTINCT o.order_id) DESC LIMIT 1",
      definitions=True),
]
