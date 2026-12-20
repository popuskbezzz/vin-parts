"""Persistent extension of vin_parts.py for the PostgreSQL practice database.

Install: python -m pip install "psycopg[binary]"
Run: python vin_parts_postgres.py --buy O1
Read in a new process: python vin_parts_postgres.py --orders
Password is requested locally and is never written to a file.
Reference: https://www.psycopg.org/psycopg3/docs/basic/transactions.html
"""

import argparse
import getpass
import os
import sys

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    raise SystemExit('Установи драйвер: python -m pip install "psycopg[binary]"')

from vin_parts import DEMO_CATEGORY, DEMO_VIN, MESSAGES, rub, search

EXTRA_MESSAGES = {
    "selection_changed": "Данные автомобиля или совместимость изменились. Повтори поиск.",
}


def load_catalog(conn):
    """Read a coherent snapshot and build the same indexes as the Python prototype.

    The whole demo catalog is loaded; this is not a large-catalog optimization.
    """
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with conn.cursor(row_factory=dict_row) as cur:
            vehicles = {r["vin"]: r["configuration_id"] for r in cur.execute(
                "SELECT vin, configuration_id FROM vin_parts.vehicle")}
            configurations = {r["configuration_id"]: r["description"]
                              for r in cur.execute("SELECT * FROM vin_parts.configuration")}
            categories = {r["category_id"]: (r["name"], r["parent_id"], r["is_leaf"])
                          for r in cur.execute("SELECT * FROM vin_parts.category")}
            parts = {r["part_id"]: (r["brand"], r["article"], r["category_id"])
                     for r in cur.execute("SELECT * FROM vin_parts.part")}
            offers = {r["offer_id"]: {
                "part": r["part_id"], "source": r["source"],
                "price_kop": r["price_kop"], "available": r["available"],
                "days": r["delivery_days"],
            } for r in cur.execute("SELECT * FROM vin_parts.offer")}
            fitment_index = {}
            for row in cur.execute("SELECT * FROM vin_parts.fitment WHERE confirmed"):
                key = (row["configuration_id"], parts[row["part_id"]][2])
                fitment_index.setdefault(key, []).append(row["part_id"])
    offer_index = {}
    for offer_id, offer in offers.items():
        offer_index.setdefault(offer["part"], []).append(offer_id)
    return dict(vehicles=vehicles, configurations=configurations,
                categories=categories, parts=parts, offers=offers,
                fitment_index=fitment_index, offer_index=offer_index)


def place_order_db(conn, selection, offer_id):
    """Recheck fitment and terms, allocate stock and insert the order atomically.

    Call with an autocommit connection, outside any other transaction.
    A row lock serializes allocation of a given offer. Shared locks keep the
    vehicle, fitment, part and category used by this order stable until commit.
    """
    if selection["status"] != "ok" or offer_id not in selection["offers"]:
        return "offer_not_selected", None
    quantity = selection["quantity"]
    if type(quantity) is not int or quantity < 1:
        return "invalid_quantity", None
    snapshot = selection["offers"][offer_id]
    with conn.transaction():
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""
                SELECT part_id AS part, source, price_kop, available,
                       delivery_days AS days
                FROM vin_parts.offer WHERE offer_id = %s FOR UPDATE
            """, (offer_id,))
            offer = cur.fetchone()
            if offer is None or offer["available"] < quantity:
                return "no_available_offer", None
            if any(offer[field] != snapshot[field]
                   for field in ("part", "source", "price_kop", "days")):
                return "offer_changed", None
            cur.execute("""
                SELECT v.vin
                FROM vin_parts.vehicle AS v
                JOIN vin_parts.fitment AS f
                  ON f.configuration_id = v.configuration_id
                JOIN vin_parts.part AS p ON p.part_id = f.part_id
                JOIN vin_parts.category AS c ON c.category_id = p.category_id
                WHERE v.vin = %s AND v.configuration_id = %s
                  AND p.part_id = %s AND p.category_id = %s
                  AND f.confirmed AND c.is_leaf
                FOR SHARE OF v, f, p, c
            """, (selection["vin"], selection["configuration"],
                  offer["part"], selection["category"]))
            if cur.fetchone() is None:
                return "selection_changed", None
            status = "reserved" if offer["source"] == "warehouse" else "awaiting_supply"
            cur.execute("""
                UPDATE vin_parts.offer SET available = available - %s
                WHERE offer_id = %s
            """, (quantity, offer_id))
            cur.execute("""
                INSERT INTO vin_parts.customer_order
                  (vin, offer_id, quantity, price_kop, delivery_days, source, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING order_id AS id, vin, offer_id AS offer, quantity,
                          price_kop, delivery_days AS days, total_kop, status
            """, (selection["vin"], offer_id, quantity, offer["price_kop"],
                  offer["days"], offer["source"], status))
            order = cur.fetchone()
    # Success is returned only after the transaction context commits.
    return "order_created", order


def state_name(status):
    return {"reserved": "зарезервирован", "awaiting_supply": "ожидает поставки"}[status]


def print_order(order):
    print(f'Заказ № {order["id"]} | {order["offer"]} | {order["quantity"]} шт. '
          f'| {state_name(order["status"])} | {rub(int(order["total_kop"]))}')


def print_stock(conn):
    print("Остатки в PostgreSQL:")
    for row in conn.execute("""
        SELECT offer_id, available FROM vin_parts.offer ORDER BY offer_id
    """):
        print(f'{row[0]} | {row[1]} шт.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--user", default="postgres")
    parser.add_argument("--database", default="vin_parts_practice")
    parser.add_argument("--vin", default=DEMO_VIN)
    parser.add_argument("--category", default=DEMO_CATEGORY)
    parser.add_argument("--quantity", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--buy", metavar="OFFER_ID")
    mode.add_argument("--orders", action="store_true", help="Прочитать последние 20 заказов")
    args = parser.parse_args()
    password = os.environ.get("PGPASSWORD")
    if password is None:
        password = getpass.getpass("Пароль PostgreSQL: ")
    try:
        with psycopg.connect(host=args.host, port=args.port, user=args.user,
                             dbname=args.database, password=password,
                             connect_timeout=10, autocommit=True,
                             application_name="vin_parts_practice") as conn:
            print(f"База данных: {conn.info.dbname}")
            if args.orders:
                with conn.cursor(row_factory=dict_row) as cur:
                    rows = cur.execute("""
                        SELECT order_id AS id, offer_id AS offer, quantity, status, total_kop
                        FROM vin_parts.customer_order ORDER BY order_id DESC LIMIT 20
                    """).fetchall()
                print("Последние заказы из PostgreSQL:")
                if not rows:
                    print("Заказов пока нет.")
                for row in rows:
                    print_order(row)
            else:
                catalog = load_catalog(conn)
                result = search(catalog, args.vin, args.category, args.quantity)
                result["configuration"] = catalog["vehicles"].get(result["vin"])
                print(MESSAGES[result["status"]])
                if result["vehicle"]:
                    print(f'Автомобиль: {result["vehicle"]}')
                for offer_id, offer in result["offers"].items():
                    brand, article, _ = catalog["parts"][offer["part"]]
                    source = "склад" if offer["source"] == "warehouse" else "поставщик"
                    print(f'{offer_id} | {brand} {article} | {rub(offer["price_kop"])} '
                          f'| {source} | {offer["available"]} шт. | {offer["days"]} дн.')
                if args.buy:
                    status, order = place_order_db(conn, result, args.buy)
                    print((MESSAGES | EXTRA_MESSAGES)[status])
                    if order:
                        print_order(order)
            print_stock(conn)
    except psycopg.errors.DeadlockDetected:
        print("Конфликт параллельных операций. Заказ не сохранён; повтори поиск.", file=sys.stderr)
        return 1
    except psycopg.Error as exc:
        print(f"Ошибка PostgreSQL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
