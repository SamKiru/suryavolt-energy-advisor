from pathlib import Path
from typing import Optional

import pandas as pd


APP_DIR = Path(__file__).resolve().parents[1]
CATALOGUE_PATH = APP_DIR / "data" / "catalogue.csv"


class CatalogueEngine:
    """Loads and validates Suryavolt products and configurations."""

    def __init__(self, catalogue_path: Path = CATALOGUE_PATH):
        self.catalogue = pd.read_csv(catalogue_path)

        self.catalogue["price_inr"] = pd.to_numeric(
            self.catalogue["price_inr"], errors="coerce"
        )

        self.catalogue["rated_w"] = pd.to_numeric(
            self.catalogue["rated_w"], errors="coerce"
        )

        self.catalogue["system_voltage_v"] = pd.to_numeric(
            self.catalogue["system_voltage_v"], errors="coerce"
        )

        self.catalogue["max_pv_wp"] = pd.to_numeric(
            self.catalogue["max_pv_wp"], errors="coerce"
        )

        self.catalogue["usable_kwh"] = pd.to_numeric(
            self.catalogue["usable_kwh"], errors="coerce"
        )

    def get_category(self, category: str) -> pd.DataFrame:
        """Return products belonging to a category."""
        return self.catalogue[
            self.catalogue["category"] == category
        ].copy()

    def get_inverters(self, system_type: Optional[str] = None) -> pd.DataFrame:
        """Return available inverter products."""
        categories = ["home_ups", "solar_hybrid", "grid_tie_solar"]

        products = self.catalogue[
            self.catalogue["category"].isin(categories)
        ].copy()

        if system_type:
            products = products[
                products["category"] == system_type
            ]

        return products.sort_values("price_inr")

    def get_batteries(self, voltage: Optional[int] = None) -> pd.DataFrame:
        """Return batteries, optionally filtered by voltage."""
        batteries = self.get_category("battery")

        if voltage is not None:
            batteries = batteries[
                batteries["system_voltage_v"] == voltage
            ]

        return batteries.sort_values("price_inr")

    def find_inverters_for_load(
        self,
        required_load_w: float,
        system_type: Optional[str] = None,
        safety_margin: float = 1.25
    ) -> pd.DataFrame:
        """
        Find inverters with sufficient continuous rated output.

        The safety margin is an initial screening assumption.
        Motor starting surge and appliance-specific requirements
        must be checked separately.
        """
        if required_load_w <= 0:
            raise ValueError("Required load must be greater than zero.")

        minimum_rating = required_load_w * safety_margin

        products = self.get_inverters(system_type)

        suitable = products[
            products["rated_w"] >= minimum_rating
        ].copy()

        return suitable.sort_values("price_inr")

    def validate_battery_compatibility(
        self,
        inverter_sku: str,
        battery_sku: str
    ) -> dict:
        """
        Check nominal voltage and basic category compatibility.

        This is only a preliminary screening check.
        Chemistry, BMS, charger, current limits and wiring
        require manufacturer/installer verification.
        """
        inverter = self.catalogue[
            self.catalogue["sku"] == inverter_sku
        ]

        battery = self.catalogue[
            self.catalogue["sku"] == battery_sku
        ]

        if inverter.empty or battery.empty:
            return {
                "compatible": False,
                "reason": "Unknown inverter or battery SKU."
            }

        inv = inverter.iloc[0]
        bat = battery.iloc[0]

        if inv["category"] not in ["home_ups", "solar_hybrid"]:
            return {
                "compatible": False,
                "reason": "Selected inverter does not support battery backup."
            }

        if bat["category"] != "battery":
            return {
                "compatible": False,
                "reason": "Selected product is not a battery."
            }

        if pd.isna(inv["system_voltage_v"]):
            return {
                "compatible": False,
                "reason": "Inverter battery voltage is unspecified."
            }

        if inv["system_voltage_v"] != bat["system_voltage_v"]:
            return {
                "compatible": False,
                "reason": (
                    f"Voltage mismatch: inverter "
                    f"{inv['system_voltage_v']}V, battery "
                    f"{bat['system_voltage_v']}V."
                )
            }

        return {
            "compatible": True,
            "reason": (
                "Nominal voltage matches. Verify chemistry, BMS, "
                "charger settings, current limits and manufacturer approval."
            )
        }

    def calculate_equipment_cost(
        self,
        inverter_sku: str,
        battery_sku: Optional[str] = None,
        pv_capacity_kwp: float = 0.0
    ) -> dict:
        """Calculate listed equipment cost, excluding unlisted costs."""
        inverter = self.catalogue[
            self.catalogue["sku"] == inverter_sku
        ]

        if inverter.empty:
            raise ValueError(f"Unknown inverter SKU: {inverter_sku}")

        inv = inverter.iloc[0]

        if inv["category"] not in [
            "home_ups", "solar_hybrid", "grid_tie_solar"
        ]:
            raise ValueError("Selected SKU is not an inverter.")

        if pv_capacity_kwp < 0:
            raise ValueError("PV capacity cannot be negative.")

        if battery_sku and inv["category"] == "grid_tie_solar":
            raise ValueError(
                "Grid-tie inverter does not provide battery backup."
            )

        if battery_sku:
            compatibility = self.validate_battery_compatibility(
                inverter_sku, battery_sku
            )

            if not compatibility["compatible"]:
                raise ValueError(compatibility["reason"])

        if pv_capacity_kwp > 0 and inv["category"] == "home_ups":
            raise ValueError("Home UPS does not support solar input.")

        if pv_capacity_kwp > 0:
            if not inv["solar_input"]:
                raise ValueError("Selected inverter does not support solar.")

            maximum_pv = float(inv["max_pv_wp"])

            if pv_capacity_kwp * 1000 > maximum_pv:
                raise ValueError(
                    f"PV capacity exceeds inverter limit of "
                    f"{maximum_pv:.0f} Wp."
                )

        inverter_cost = float(inv["price_inr"])
        battery_cost = 0.0
        solar_kit_cost = 0.0

        if battery_sku:
            battery = self.catalogue[
                self.catalogue["sku"] == battery_sku
            ].iloc[0]

            battery_cost = float(battery["price_inr"])

        if pv_capacity_kwp > 0:
            kit = self.get_category("solar_kit").iloc[0]

            solar_kit_cost = (
                float(kit["price_inr"]) * pv_capacity_kwp
            )

        total = inverter_cost + battery_cost + solar_kit_cost

        return {
            "inverter_sku": inverter_sku,
            "battery_sku": battery_sku,
            "pv_capacity_kwp": pv_capacity_kwp,
            "inverter_cost_inr": round(inverter_cost, 2),
            "battery_cost_inr": round(battery_cost, 2),
            "solar_kit_cost_inr": round(solar_kit_cost, 2),
            "equipment_total_inr": round(total, 2),
            "cost_scope": (
                "Indicative listed equipment cost only. "
                "Installation, approvals, wiring changes, "
                "additional equipment and other unlisted costs excluded."
            )
        }


if __name__ == "__main__":
    engine = CatalogueEngine()

    print("Loaded products:", len(engine.catalogue))

    print("\nSuitable inverters for a 1000W essential load:")
    print(
        engine.find_inverters_for_load(1000)[
            ["sku", "rated_w", "price_inr"]
        ].to_string(index=False)
    )

    print("\nBattery compatibility test:")
    print(
        engine.validate_battery_compatibility(
            "HELIOS-1800",
            "BAT-LFP-24-100"
        )
    )

    print("\nExample equipment cost:")
    print(
        engine.calculate_equipment_cost(
            inverter_sku="HELIOS-1800",
            battery_sku="BAT-LFP-24-100",
            pv_capacity_kwp=1.0
        )
    )
