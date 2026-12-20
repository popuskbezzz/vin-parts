"""Procedural prototype for selecting and ordering parts from a synthetic catalog."""

import argparse
import re

VIN_PATTERN = re.compile(r"[A-HJ-NPR-Z0-9]{17}", re.ASCII)
DEMO_VIN = "XTA00000000000001"
DEMO_CATEGORY = "front-pads"

MESSAGES = {
    "invalid_vin": "VIN должен содержать 17 латинских букв и цифр без I, O, Q.",
    "unknown_vin": "В учебном каталоге нет записи с этим VIN.",
    "needs_vehicle_details": "Уточните конфигурацию автомобиля.",
    "invalid_category": "Выберите конечную категорию из каталога.",
    "invalid_quantity": "Количество должно быть целым положительным числом.",
    "no_confirmed_fitment": "В этой категории нет подтверждённой совместимости.",
    "no_available_offer": "Совместимые позиции найдены, но нет нужного количества.",
    "offer_not_selected": "Предложение отсутствует в результатах этого поиска.",
    "offer_changed": "Цена или срок изменились. Повторите поиск.",
    "ok": "Предложения найдены.",
    "order_created": "Заказ создан.",
}


def demo_catalog():
    """Independent synthetic data and indexes for each program run."""
    vehicles = {
        DEMO_VIN: "C1",
        "XTA00000000000002": "C2",
        "XTA00000000000003": None,
    }
    configurations = {
        "C1": "Учебный автомобиль, конфигурация 1",
        "C2": "Учебный автомобиль, конфигурация 2",
    }
    categories = {
        "brakes": ("Тормозная система", None, False),
        DEMO_CATEGORY: ("Передние колодки", "brakes", True),
        "rear-pads": ("Задние колодки", "brakes", True),
    }
    parts = {
        "P1": ("Учебный бренд", "DEMO-A1", DEMO_CATEGORY),
        "P2": ("Учебный бренд", "DEMO-B1", DEMO_CATEGORY),
        "P3": ("Учебный бренд", "DEMO-C1", "rear-pads"),
    }
    fitments = [
        ("C1", "P1", "confirmed"),
        ("C1", "P2", "unconfirmed"),
        ("C1", "P3", "confirmed"),
        ("C2", "P2", "confirmed"),
    ]
    # price_kop is per unit; available is in units, days is a delivery estimate.
    offers = {
        "O1": dict(part="P1", source="warehouse", price_kop=350000,
                   available=2, days=0),
        "O2": dict(part="P1", source="supplier", price_kop=310000,
                   available=5, days=3),
        "O3": dict(part="P2", source="warehouse", price_kop=260000,
                   available=3, days=0),
        "O4": dict(part="P3", source="warehouse", price_kop=180000,
                   available=0, days=0),
    }
    by_vehicle_category = {}
    for config, part, state in fitments:
        if state == "confirmed":
            key = (config, parts[part][2])
            by_vehicle_category.setdefault(key, []).append(part)
    by_part = {}
    for offer_id, offer in offers.items():
        by_part.setdefault(offer["part"], []).append(offer_id)
    return {
        "vehicles": vehicles,
        "configurations": configurations,
        "categories": categories,
        "parts": parts,
        "offers": offers,
        "fitment_index": by_vehicle_category,
        "offer_index": by_part,
        "orders": [],
    }


def search(catalog, raw_vin, category, quantity):
    """Return the status, matching part count, and an offer snapshot."""
    entered = raw_vin.strip()
    vin = entered.upper()
    result = {"vin": vin, "category": category, "quantity": quantity,
              "vehicle": None, "compatible_count": 0, "offers": {}}
    if not entered.isascii() or not VIN_PATTERN.fullmatch(vin):
        return dict(result, status="invalid_vin")
    if vin not in catalog["vehicles"]:
        return dict(result, status="unknown_vin")
    config = catalog["vehicles"][vin]
    if config is None:
        return dict(result, status="needs_vehicle_details")
    result["vehicle"] = catalog["configurations"][config]
    if category not in catalog["categories"] or not catalog["categories"][category][2]:
        return dict(result, status="invalid_category")
    if type(quantity) is not int or quantity < 1:
        return dict(result, status="invalid_quantity")
    part_ids = catalog["fitment_index"].get((config, category), ())
    result["compatible_count"] = len(part_ids)
    if not part_ids:
        return dict(result, status="no_confirmed_fitment")
    available = []
    for part_id in part_ids:
        for offer_id in catalog["offer_index"].get(part_id, ()):
            offer = catalog["offers"][offer_id]
            if offer["available"] >= quantity:
                available.append((offer_id, offer.copy()))
    available.sort(key=lambda item: (
        item[1]["price_kop"], item[1]["days"], item[0]
    ))
    result["offers"] = dict(available)
    return dict(result, status="ok" if available else "no_available_offer")


def place_order(catalog, selection, offer_id):
    """Accept an offer from the search result after rechecking its terms."""
    if selection["status"] != "ok" or offer_id not in selection["offers"]:
        return "offer_not_selected", None
    old_offer = selection["offers"][offer_id]
    offer = catalog["offers"].get(offer_id)
    quantity = selection["quantity"]
    if offer is None or offer["available"] < quantity:
        return "no_available_offer", None
    for field in ("part", "source", "price_kop", "days"):
        if offer[field] != old_offer[field]:
            return "offer_changed", None
    order = {
        "id": len(catalog["orders"]) + 1,
        "vin": selection["vin"], "offer": offer_id, "quantity": quantity,
        "price_kop": offer["price_kop"], "days": offer["days"],
        "total_kop": offer["price_kop"] * quantity,
        "status": ("reserved" if offer["source"] == "warehouse"
                   else "awaiting_supply"),
    }
    offer["available"] -= quantity
    catalog["orders"].append(order)
    return "order_created", order


def rub(amount):
    return f"{amount // 100},{amount % 100:02d} руб."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vin", default=DEMO_VIN)
    parser.add_argument("--category", default=DEMO_CATEGORY)
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument("--buy", metavar="OFFER_ID",
                        help="Выбрать предложение, например O1 или O2.")
    args = parser.parse_args()
    catalog = demo_catalog()
    result = search(catalog, args.vin, args.category, args.quantity)
    print(MESSAGES[result["status"]])
    if result["vehicle"]:
        print(f'Автомобиль: {result["vehicle"]}')
    for offer_id, offer in result["offers"].items():
        brand, article, _ = catalog["parts"][offer["part"]]
        source = "склад" if offer["source"] == "warehouse" else "поставщик"
        print(f'{offer_id} | {brand} {article} | {rub(offer["price_kop"])} '
              f'| {source} | {offer["available"]} шт. | {offer["days"]} дн.')
    if args.buy:
        status, order = place_order(catalog, result, args.buy)
        print(MESSAGES[status])
        if order:
            state = ("зарезервирован" if order["status"] == "reserved"
                     else "ожидает поставки")
            print(f'Заказ № {order["id"]} | {state} | {rub(order["total_kop"])}')


if __name__ == "__main__":
    main()
