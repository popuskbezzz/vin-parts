"""Reproducible checks. Run: python check_vin_parts.py --db

Database fixtures are created inside rollback-only transactions. Existing
catalog records and orders are not changed. Identity sequences may have gaps.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import uuid

from vin_parts import DEMO_CATEGORY, DEMO_VIN, demo_catalog, place_order, search


def require(value, message):
    if not value:
        raise AssertionError(message)


def python_checks():
    done = []
    cases = [
        ("P01_valid", DEMO_VIN, DEMO_CATEGORY, 1, "ok"),
        ("P02_normalize", " " + DEMO_VIN.lower() + " ", DEMO_CATEGORY, 1, "ok"),
        ("P03_short_vin", "123", DEMO_CATEGORY, 1, "invalid_vin"),
        ("P04_forbidden_letter", "XTA0000000000000I", DEMO_CATEGORY, 1, "invalid_vin"),
        ("P05_unicode", "ſ" + DEMO_VIN[1:], DEMO_CATEGORY, 1, "invalid_vin"),
        ("P06_unknown", "XTA00000000000009", DEMO_CATEGORY, 1, "unknown_vin"),
        ("P07_configuration", "XTA00000000000003", DEMO_CATEGORY, 1, "needs_vehicle_details"),
        ("P08_parent", DEMO_VIN, "brakes", 1, "invalid_category"),
        ("P09_category", DEMO_VIN, "missing", 1, "invalid_category"),
        ("P10_zero", DEMO_VIN, DEMO_CATEGORY, 0, "invalid_quantity"),
        ("P11_negative", DEMO_VIN, DEMO_CATEGORY, -1, "invalid_quantity"),
        ("P12_fraction", DEMO_VIN, DEMO_CATEGORY, 1.5, "invalid_quantity"),
        ("P13_boolean", DEMO_VIN, DEMO_CATEGORY, True, "invalid_quantity"),
        ("P14_fitment", "XTA00000000000002", "rear-pads", 1, "no_confirmed_fitment"),
        ("P15_zero_stock", DEMO_VIN, "rear-pads", 1, "no_available_offer"),
        ("P16_quantity", DEMO_VIN, DEMO_CATEGORY, 6, "no_available_offer"),
    ]
    for name, vin, category, quantity, expected in cases:
        require(search(demo_catalog(), vin, category, quantity)["status"] == expected, name)
        done.append(name)
    catalog = demo_catalog()
    result = search(catalog, DEMO_VIN, DEMO_CATEGORY, 1)
    require(list(result["offers"]) == ["O2", "O1"] and result["compatible_count"] == 1, "P17_sort_fitment")
    done.append("P17_sort_fitment")
    require(place_order(catalog, result, "O3") == ("offer_not_selected", None), "P18_selection")
    done.append("P18_selection")
    catalog["offers"]["O1"]["price_kop"] += 1
    require(place_order(catalog, result, "O1")[0] == "offer_changed" and not catalog["orders"], "P19_price")
    done.append("P19_price")
    catalog["offers"]["O1"]["price_kop"] -= 1
    status, order = place_order(catalog, result, "O2")
    require(status == "order_created" and order["status"] == "awaiting_supply"
            and order["total_kop"] == 310000 and catalog["offers"]["O2"]["available"] == 4, "P20_supplier")
    done.append("P20_supplier")
    two = search(catalog, DEMO_VIN, DEMO_CATEGORY, 2)
    status, order = place_order(catalog, two, "O1")
    require(status == "order_created" and order["total_kop"] == 700000
            and order["status"] == "reserved" and catalog["offers"]["O1"]["available"] == 0, "P21_warehouse")
    done.append("P21_warehouse")
    require(place_order(catalog, result, "O1") == ("no_available_offer", None), "P22_exhausted")
    done.append("P22_exhausted")
    return done


class FailingCursor:
    """Inject a client failure at INSERT to check rollback after stock UPDATE."""
    def __init__(self, cursor):
        self.cursor = cursor

    def __enter__(self):
        self.cursor.__enter__()
        return self

    def __exit__(self, *args):
        return self.cursor.__exit__(*args)

    def execute(self, query, params=None):
        if "INSERT INTO vin_parts.customer_order" in query:
            raise RuntimeError("TEST_INSERT_FAILURE")
        return self.cursor.execute(query, params)

    def fetchone(self):
        return self.cursor.fetchone()


class FailingConnection:
    def __init__(self, connection):
        self.connection = connection

    def transaction(self):
        return self.connection.transaction()

    def cursor(self, **kwargs):
        return FailingCursor(self.connection.cursor(**kwargs))


def database_checks(conn):
    from vin_parts_postgres import place_order_db
    done = []
    token = uuid.uuid4().hex[:12]
    config, part, category = "CHECK_C_" + token, "CHECK_P_" + token, "CHECK_K_" + token
    warehouse, supplier = "CHECK_W_" + token, "CHECK_S_" + token
    vin = "ZZA" + uuid.uuid4().hex[:14].upper()
    with conn.transaction(force_rollback=True):
        conn.execute("INSERT INTO vin_parts.configuration VALUES (%s,%s)", (config, "Test configuration"))
        conn.execute("INSERT INTO vin_parts.vehicle VALUES (%s,%s)", (vin, config))
        conn.execute("INSERT INTO vin_parts.category(category_id,name,is_leaf) VALUES (%s,%s,true)", (category, "Test category"))
        conn.execute("INSERT INTO vin_parts.part(part_id,brand,article,category_id) VALUES (%s,%s,%s,%s)", (part, "CHECK", token, category))
        conn.execute("INSERT INTO vin_parts.fitment VALUES (%s,%s,true)", (config, part))
        conn.execute("INSERT INTO vin_parts.offer VALUES (%s,%s,'warehouse',350000,2,0),(%s,%s,'supplier',310000,5,3)", (warehouse, part, supplier, part))
        snapshots = {
            warehouse: dict(part=part, source="warehouse", price_kop=350000, available=2, days=0),
            supplier: dict(part=part, source="supplier", price_kop=310000, available=5, days=3),
        }
        selection = dict(status="ok", vin=vin, configuration=config,
                         category=category, quantity=1, offers=snapshots)
        before_count = conn.execute("SELECT count(*) FROM vin_parts.customer_order WHERE vin=%s", (vin,)).fetchone()[0]
        try:
            place_order_db(FailingConnection(conn), selection, warehouse)
        except RuntimeError as exc:
            require(str(exc) == "TEST_INSERT_FAILURE", "D01_failure")
        else:
            raise AssertionError("D01_failure was not injected")
        require(conn.execute("SELECT available FROM vin_parts.offer WHERE offer_id=%s", (warehouse,)).fetchone()[0] == 2, "D01_rollback_stock")
        require(conn.execute("SELECT count(*) FROM vin_parts.customer_order WHERE vin=%s", (vin,)).fetchone()[0] == before_count, "D01_rollback_order")
        done.append("D01_atomic_rollback")
        require(place_order_db(conn, selection, "missing")[0] == "offer_not_selected", "D02_selection")
        done.append("D02_selection")
        conn.execute("UPDATE vin_parts.offer SET price_kop=350001 WHERE offer_id=%s", (warehouse,))
        require(place_order_db(conn, selection, warehouse)[0] == "offer_changed", "D03_price")
        conn.execute("UPDATE vin_parts.offer SET price_kop=350000 WHERE offer_id=%s", (warehouse,))
        done.append("D03_price")
        conn.execute("UPDATE vin_parts.fitment SET confirmed=false WHERE configuration_id=%s AND part_id=%s", (config, part))
        require(place_order_db(conn, selection, warehouse)[0] == "selection_changed", "D04_fitment")
        conn.execute("UPDATE vin_parts.fitment SET confirmed=true WHERE configuration_id=%s AND part_id=%s", (config, part))
        done.append("D04_fitment")
        conn.execute("UPDATE vin_parts.vehicle SET configuration_id=NULL WHERE vin=%s", (vin,))
        require(place_order_db(conn, selection, warehouse)[0] == "selection_changed", "D05_configuration")
        conn.execute("UPDATE vin_parts.vehicle SET configuration_id=%s WHERE vin=%s", (config, vin))
        done.append("D05_configuration")
        selection["quantity"] = 2
        status, order = place_order_db(conn, selection, warehouse)
        require(status == "order_created" and int(order["total_kop"]) == 700000
                and order["status"] == "reserved", "D06_order")
        require(conn.execute("SELECT available FROM vin_parts.offer WHERE offer_id=%s", (warehouse,)).fetchone()[0] == 0, "D06_stock")
        done.append("D06_warehouse_total")
        require(place_order_db(conn, selection, warehouse)[0] == "no_available_offer", "D07_exhausted")
        done.append("D07_exhausted")
        selection["quantity"] = 1
        status, order = place_order_db(conn, selection, supplier)
        require(status == "order_created" and order["status"] == "awaiting_supply", "D08_supplier")
        done.append("D08_supplier")
        invalid = [
            ("UPDATE vin_parts.offer SET available=-1 WHERE offer_id=%s", (warehouse,), "23514", "D09_negative_stock"),
            ("UPDATE vin_parts.offer SET price_kop=-1 WHERE offer_id=%s", (warehouse,), "23514", "D10_negative_price"),
            ("UPDATE vin_parts.customer_order SET quantity=0 WHERE vin=%s", (vin,), "23514", "D11_zero_quantity"),
            ("INSERT INTO vin_parts.vehicle VALUES ('123',NULL)", (), "23514", "D12_vin_format"),
            ("UPDATE vin_parts.offer SET part_id='CHECK_MISSING' WHERE offer_id=%s", (warehouse,), "23503", "D13_foreign_key"),
        ]
        import psycopg
        for query, params, code, name in invalid:
            actual = None
            try:
                with conn.transaction():
                    conn.execute(query, params)
            except psycopg.Error as exc:
                actual = exc.sqlstate
            require(actual == code, name)
            done.append(name)
    require(conn.execute("SELECT count(*) FROM vin_parts.vehicle WHERE vin=%s", (vin,)).fetchone()[0] == 0, "D14_fixture_cleanup")
    done.append("D14_fixture_cleanup")
    return done


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", action="store_true")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--user", default="postgres")
    parser.add_argument("--database", default="vin_parts_practice")
    args = parser.parse_args()
    result = {"python": python_checks()}
    print(f'Python checks: {len(result["python"])}/{len(result["python"])} PASS')
    if args.db:
        import psycopg
        password = os.environ.get("PGPASSWORD")
        if password is None:
            password = getpass.getpass("Пароль PostgreSQL: ")
        with psycopg.connect(host=args.host, port=args.port, user=args.user,
                             dbname=args.database, password=password,
                             autocommit=True, connect_timeout=10) as conn:
            result["postgresql_version"] = conn.execute("SHOW server_version").fetchone()[0]
            result["database"] = conn.info.dbname
            result["postgresql"] = database_checks(conn)
        print(f'PostgreSQL checks: {len(result["postgresql"])}/{len(result["postgresql"])} PASS')
        print("Test records rolled back; existing orders and stock preserved.")
    path = Path(__file__).resolve().with_name("validation_results.json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ALL CHECKS PASSED")
    print("Details: validation_results.json")


if __name__ == "__main__":
    main()
