import math
import pandas as pd

from app.core.catalogue_engine import CatalogueEngine


class BatteryEngine:
    """Calculates household backup requirements."""

    def __init__(self):
        self.catalogue = CatalogueEngine()

    def calculate_backup(
        self,
        appliances: list,
        backup_hours: float,
        inverter_efficiency: float = 0.90,
        battery_usable_fraction: float = 0.80,
        safety_margin: float = 1.25
    ) -> dict:

        if backup_hours <= 0:
            raise ValueError("Backup hours must be greater than zero.")

        if not 0 < inverter_efficiency <= 1:
            raise ValueError("Invalid inverter efficiency.")

        if not 0 < battery_usable_fraction <= 1:
            raise ValueError("Invalid battery usable fraction.")

        total_load_w = 0

        for appliance in appliances:
            watts = float(appliance["watts"])
            quantity = int(appliance.get("quantity", 1))

            if watts <= 0 or quantity <= 0:
                raise ValueError("Appliance watts and quantity must be positive.")

            total_load_w += watts * quantity

        if total_load_w <= 0:
            raise ValueError("At least one appliance is required.")

        inverter_requirement_w = total_load_w * safety_margin

        required_output_energy_kwh = (
            total_load_w * backup_hours / 1000
        )

        required_usable_battery_kwh = (
            required_output_energy_kwh / inverter_efficiency
        )

        required_nominal_capacity_kwh = (
            required_usable_battery_kwh / battery_usable_fraction
        )

        return {
            "total_load_w": round(total_load_w, 2),
            "recommended_inverter_output_w": round(
                inverter_requirement_w, 2
            ),
            "backup_hours": backup_hours,
            "output_energy_kwh": round(
                required_output_energy_kwh, 3
            ),
            "required_usable_battery_kwh": round(
                required_usable_battery_kwh, 3
            ),
            "required_nominal_battery_kwh": round(
                required_nominal_capacity_kwh, 3
            ),
            "assumed_inverter_efficiency": inverter_efficiency,
            "assumed_battery_usable_fraction": battery_usable_fraction,
            "safety_margin": safety_margin
        }

    def recommend_batteries(
        self,
        required_usable_capacity_kwh: float,
        voltage: int
    ) -> pd.DataFrame:

        if required_usable_capacity_kwh <= 0:
            raise ValueError("Required usable capacity must be positive.")

        batteries = self.catalogue.get_batteries(voltage)

        suitable = batteries[
            batteries["usable_kwh"] >= required_usable_capacity_kwh
        ].copy()

        suitable = suitable.sort_values("price_inr")

        return suitable[
            [
                "sku",
                "product_name",
                "system_voltage_v",
                "usable_kwh",
                "price_inr"
            ]
        ]

    def estimate_runtime(
        self,
        battery_sku: str,
        load_w: float,
        inverter_efficiency: float = 0.90
    ) -> float:

        if load_w <= 0:
            raise ValueError("Load must be greater than zero.")

        battery = self.catalogue.get_batteries()

        selected = battery[battery["sku"] == battery_sku]

        if selected.empty:
            raise ValueError("Unknown battery SKU.")

        usable_energy = float(
            selected.iloc[0]["usable_kwh"]
        )

        runtime = (
            usable_energy * 1000 * inverter_efficiency / load_w
        )

        return round(runtime, 2)


if __name__ == "__main__":

    engine = BatteryEngine()

    household_appliances = [
        {"name": "Fan", "watts": 70, "quantity": 2},
        {"name": "LED light", "watts": 12, "quantity": 4},
        {"name": "Wi-Fi router", "watts": 15, "quantity": 1},
        {"name": "Laptop", "watts": 65, "quantity": 1}
    ]

    result = engine.calculate_backup(
        appliances=household_appliances,
        backup_hours=4
    )

    print("\nHOUSEHOLD BACKUP REQUIREMENTS")
    for key, value in result.items():
        print(f"{key}: {value}")

    print("\nCOMPATIBLE 24V BATTERY OPTIONS")
    print(
        engine.recommend_batteries(
            result["required_nominal_battery_kwh"],
            voltage=24
        ).to_string(index=False)
    )

    print("\nBATTERY RUNTIME EXAMPLE")
    print(
        "BAT-LFP-24-100:",
        engine.estimate_runtime(
            battery_sku="BAT-LFP-24-100",
            load_w=result["total_load_w"]
        ),
        "hours"
    )
