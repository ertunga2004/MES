"""Atölye hattının örnek üretim verilerini oluşturur ve yeniden kullanımda doğrular."""

from datetime import datetime

from _atolye import COMPANY, COMPANY_ABBR, CURRENCY, SeedError, connect, require


BOX = "ATL-KUTU-RENKSIZ"
COLORS = ("red", "yellow", "blue")
STORES = f"Stores - {COMPANY_ABBR}"
WIP = f"Work In Progress - {COMPANY_ABBR}"
FINISHED = f"Finished Goods - {COMPANY_ABBR}"
OPERATIONS = (
    ("Kesim", "Kesim Istasyonu"),
    ("Bantlama", "Bantlama Masasi"),
    ("Renk Ayirma", "Renk Ayirma Konveyoru"),
    ("Paketleme", "Paketleme Masasi"),
)


def ensure_fields(erp):
    fields = (
        ("Stock Entry", "mes_notification_id", "MES Notification ID", 1, "remarks"),
        ("Work Order", "mes_notification_id", "MES Notification ID", 1, "description"),
        ("Work Order", "mes_color", "MES Color", 0, "description"),
    )
    for doctype, field, label, unique, after in fields:
        existing = erp.ensure("Custom Field", [["dt", "=", doctype], ["fieldname", "=", field]], {
            "dt": doctype, "fieldname": field, "label": label, "fieldtype": "Data",
            "unique": unique, "no_copy": 1, "insert_after": after,
            "allow_on_submit": int(doctype == "Work Order" and field == "mes_notification_id"),
        })
        require(existing["fieldtype"] == "Data" and existing["unique"] == unique,
                f"Mevcut {doctype}.{field} alanı beklenen veri türü veya benzersizlik özelliğine uymuyor.")


def ensure_item(erp, code, group):
    doc = erp.ensure("Item", [["name", "=", code]], {
        "item_code": code, "item_name": code, "item_group": group,
        "stock_uom": "Nos", "is_stock_item": 1, "include_item_in_manufacturing": 1,
    })
    require(doc["stock_uom"] == "Nos" and doc["is_stock_item"] == 1 and not doc.get("disabled"),
            f"Kalem stoklu ve etkin bir Nos kalemi olmalı: {code}.")


def ensure_bom(erp, product, tape):
    materials = {BOX: 1, tape: 2}
    doc = erp.ensure("BOM", [["item", "=", product], ["company", "=", COMPANY], ["docstatus", "<", 2]], {
        "item": product, "company": COMPANY, "currency": CURRENCY, "quantity": 1,
        "with_operations": 0, "is_active": 1, "is_default": 1,
        "items": [{"item_code": item, "qty": amount} for item, amount in materials.items()],
    })
    recorded = [(row["item_code"], row["qty"]) for row in doc["items"]]
    require(not doc["with_operations"] and not doc.get("operations") and doc["quantity"] == 1
            and len(recorded) == len(materials) and dict(recorded) == materials,
            f"BOM operasyonsuz ve bir kutuya iki bantlı olmalı: {doc['name']}.")
    return erp.submit(doc)["name"]


def ensure_stock(erp):
    stock = {BOX: (100, 2), **{f"ATL-BANT-{color.upper()}": (60, 0.5) for color in COLORS}}
    marker = "MES-ATL-OPENING"
    doc = erp.ensure("Stock Entry", [["mes_notification_id", "=", marker]], {
        "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": COMPANY,
        "remarks": "MES-ATL Açılış stoğu", "mes_notification_id": marker,
        "items": [{"item_code": item, "qty": qty, "basic_rate": rate, "t_warehouse": STORES,
                   "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1}
                  for item, (qty, rate) in stock.items()],
    })
    recorded = [(row["item_code"], (row["qty"], row["basic_rate"])) for row in doc["items"]]
    require(doc["purpose"] == "Material Receipt" and doc["company"] == COMPANY and doc["docstatus"] != 2
            and all(row["t_warehouse"] == STORES for row in doc["items"])
            and len(recorded) == len(stock) and dict(recorded) == stock,
            "Mevcut açılış stoğu kaydı beklenen kalem, değer veya depolarla uyuşmuyor.")
    erp.submit(doc)


def ensure_order(erp, color, bom, description):
    product = f"ATL-KUTU-{color.upper()}"
    # B3.6, onaylı emir kapanırken mes_notification_id alanına yeni bir kimlik yazabilir.
    seed_identity = {
        "company": COMPANY, "description": description, "production_item": product, "qty": 3,
    }
    doc = erp.ensure("Work Order", [[field, "=", value] for field, value in seed_identity.items()], {
        **seed_identity, "bom_no": bom, "mes_color": color,
        "skip_transfer": 1, "source_warehouse": STORES, "wip_warehouse": WIP, "fg_warehouse": FINISHED,
        "planned_start_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    require(doc["company"] == COMPANY and doc["production_item"] == product and doc["bom_no"] == bom
            and doc["qty"] == 3 and doc["skip_transfer"] == 1 and doc["description"] == description
            and doc["mes_color"] == color and doc["docstatus"] != 2,
            f"Mevcut örnek iş emri beklenen değerlerle uyuşmuyor: {doc['name']}.")
    erp.submit(doc)


def main():
    with connect() as erp:
        require(erp.find("Company", [["name", "=", COMPANY]]), "Önce 01_kurulum_sihirbazi.py çalıştırılmalı.")
        for warehouse in (STORES, WIP, FINISHED):
            require(erp.find("Warehouse", [["name", "=", warehouse], ["company", "=", COMPANY]]),
                    f"Atölye deposu bulunamadı: {warehouse}.")
        ensure_fields(erp)
        for operation, workstation in OPERATIONS:
            erp.ensure("Workstation", [["name", "=", workstation]], {"workstation_name": workstation})
            erp.ensure("Operation", [["name", "=", operation]], {"name": operation})
        ensure_item(erp, BOX, "Raw Material")
        boms = {}
        for color in COLORS:
            tape, product = f"ATL-BANT-{color.upper()}", f"ATL-KUTU-{color.upper()}"
            ensure_item(erp, tape, "Raw Material")
            ensure_item(erp, product, "Products")
            boms[color] = ensure_bom(erp, product, tape)
        ensure_stock(erp)
        for color, bom in boms.items():
            ensure_order(erp, color, bom, f"MES-ATL {color}")
        ensure_order(erp, "red", boms["red"], "MES-TEST")


if __name__ == "__main__":
    try:
        main()
    except SeedError as error:
        raise SystemExit(str(error)) from None
