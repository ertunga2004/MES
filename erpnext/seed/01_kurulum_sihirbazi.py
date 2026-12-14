"""Atölye şirketini ERPNext'in kendi kurulum sihirbazıyla kurar."""

from datetime import date
from time import monotonic, sleep

from _atolye import COMPANY, COMPANY_ABBR, COUNTRY, CURRENCY, SeedError, connect, require


def main():
    with connect() as erp:
        company = erp.find("Company", [["name", "=", COMPANY]])
        if company:
            require((company["abbr"], company["country"], company["default_currency"]) ==
                    (COMPANY_ABBR, COUNTRY, CURRENCY), "Mevcut Atölye şirketinin alanları beklenenle uyuşmuyor.")
            print(f"var: Company {COMPANY} ({COMPANY_ABBR}, {CURRENCY})")
            return
        require(not erp.list("Company", [], limit=1), "Yerel ERPNext'te başka bir şirket var. Kurulum durduruldu.")

        year = date.today().year
        result = erp.method("frappe.desk.page.setup_wizard.setup_wizard.setup_complete", args={
            "company_name": COMPANY, "company_abbr": COMPANY_ABBR, "country": COUNTRY,
            "currency": CURRENCY, "language": "English", "timezone": "Europe/Istanbul",
            "fy_start_date": f"{year}-01-01", "fy_end_date": f"{year}-12-31",
            "chart_of_accounts": "Standard", "domain": "Manufacturing", "enable_telemetry": 0,
        })
        require(isinstance(result, dict) and result.get("status") in {"ok", "queued"},
                "ERPNext kurulum sihirbazı şirket kurulumunu onaylamadı.")

        deadline = monotonic() + 90
        while monotonic() < deadline:
            company = erp.find("Company", [["name", "=", COMPANY]])
            if company:
                print(f"oluştu: Company {COMPANY} ({COMPANY_ABBR}, {CURRENCY})")
                return
            sleep(2)
        raise SeedError("Kurulum sihirbazı tamamlandı fakat Atölye şirketi listelenmedi.")


if __name__ == "__main__":
    try:
        main()
    except SeedError as error:
        raise SystemExit(str(error)) from None
