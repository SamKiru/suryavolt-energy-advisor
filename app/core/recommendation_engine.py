from app.core.catalogue_engine import CatalogueEngine
from app.core.battery_engine import BatteryEngine
from app.core.financial_engine import FinancialEngine


class RecommendationEngine:

    def __init__(self):
        self.catalogue = CatalogueEngine()
        self.battery = BatteryEngine()
        self.finance = FinancialEngine()

    def recommend_backup_system(
        self,
        appliances,
        backup_hours,
        preferred_system="solar_hybrid",
        pv_capacity_kwp=0
    ):

        if preferred_system not in ["home_ups", "solar_hybrid"]:
            raise ValueError(
                "Backup system must be home_ups or solar_hybrid."
            )

        if preferred_system == "home_ups" and pv_capacity_kwp > 0:
            raise ValueError(
                "Home UPS cannot be configured with solar PV."
            )

        if preferred_system == "solar_hybrid" and pv_capacity_kwp <= 0:
            raise ValueError(
                "Solar hybrid recommendation requires positive PV capacity."
            )

        backup = self.battery.calculate_backup(
            appliances=appliances,
            backup_hours=backup_hours
        )

        inverter_options = self.catalogue.find_inverters_for_load(
            required_load_w=backup["total_load_w"],
            system_type=preferred_system
        )

        inverter_options = inverter_options[
            inverter_options["system_voltage_v"].notna()
        ]

        if pv_capacity_kwp > 0:
            inverter_options = inverter_options[
                inverter_options["max_pv_wp"] >= pv_capacity_kwp * 1000
            ]

        results = []

        for _, inverter in inverter_options.iterrows():

            voltage = int(inverter["system_voltage_v"])

            batteries = self.battery.recommend_batteries(
                required_usable_capacity_kwh=(
                    backup["required_usable_battery_kwh"]
                ),
                voltage=voltage
            )

            for _, battery in batteries.iterrows():

                compatibility = self.catalogue.validate_battery_compatibility(
                    inverter["sku"],
                    battery["sku"]
                )

                if not compatibility["compatible"]:
                    continue

                cost = self.catalogue.calculate_equipment_cost(
                    inverter_sku=inverter["sku"],
                    battery_sku=battery["sku"],
                    pv_capacity_kwp=pv_capacity_kwp
                )

                results.append({
                    "inverter_sku": inverter["sku"],
                    "inverter_name": inverter["product_name"],
                    "inverter_rating_w": float(inverter["rated_w"]),
                    "battery_sku": battery["sku"],
                    "battery_name": battery["product_name"],
                    "battery_usable_kwh": float(battery["usable_kwh"]),
                    "system_voltage_v": voltage,
                    "equipment_cost_inr": cost["equipment_total_inr"],
                    "compatibility_note": compatibility["reason"],
                    "cost_scope": cost["cost_scope"]
                })

        results.sort(key=lambda item: item["equipment_cost_inr"])

        return {
            "backup_requirements": backup,
            "preferred_system": preferred_system,
            "pv_capacity_kwp": pv_capacity_kwp,
            "recommendations": results,
            "recommendation_count": len(results),
            "important_note": (
                "Preliminary catalogue screening only. Verify battery "
                "chemistry, BMS, charging profile, current limits, surge "
                "requirements, PV design and manufacturer approval. "
                "Listed equipment costs exclude installation and other "
                "unlisted costs."
            )
        }


if __name__ == "__main__":

    engine = RecommendationEngine()

    appliances = [
        {"name": "Fan", "watts": 70, "quantity": 2},
        {"name": "LED", "watts": 12, "quantity": 4},
        {"name": "Router", "watts": 15, "quantity": 1},
        {"name": "Laptop", "watts": 65, "quantity": 1}
    ]

    result = engine.recommend_backup_system(
        appliances=appliances,
        backup_hours=4,
        preferred_system="solar_hybrid",
        pv_capacity_kwp=1.0
    )

    print("\nBACKUP REQUIREMENTS")
    for key, value in result["backup_requirements"].items():
        print(f"{key}: {value}")

    print("\nRECOMMENDED EQUIPMENT")

    for item in result["recommendations"]:
        print("\n-------------------------------")
        for key, value in item.items():
            print(f"{key}: {value}")

    print("\nTOTAL MATCHES:", result["recommendation_count"])
    print("\nNOTE:", result["important_note"])
