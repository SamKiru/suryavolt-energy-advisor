import json
from pathlib import Path


class FinancialEngine:
    """Transparent, configuration-driven household financial calculations."""

    def __init__(self, config_path=None):
        if config_path is None:
            config_path = (
                Path(__file__).resolve().parents[1]
                / "data"
                / "financial_assumptions.json"
            )

        with open(config_path, "r", encoding="utf-8-sig") as f:
            self.config = json.load(f)

        self.tariff = self.config["domestic_tariff"]
        self.solar = self.config["solar_assumptions"]
        self.export = self.config["export_settlement"]

    def estimate_monthly_solar_generation(
        self,
        solar_capacity_kwp,
        daily_yield_kwh_per_kwp=None,
        performance_ratio=None
    ):
        if solar_capacity_kwp < 0:
            raise ValueError("Solar capacity cannot be negative.")

        daily_yield = (
            daily_yield_kwh_per_kwp
            if daily_yield_kwh_per_kwp is not None
            else self.solar["daily_generation_kwh_per_kwp"]
        )

        performance = (
            performance_ratio
            if performance_ratio is not None
            else self.solar["performance_ratio"]
        )

        if daily_yield < 0:
            raise ValueError("Solar yield cannot be negative.")

        if not 0 < performance <= 1:
            raise ValueError("Performance ratio must be between 0 and 1.")

        return round(
            solar_capacity_kwp * daily_yield * 30 * performance,
            2
        )

    def calculate_monthly_savings(
        self,
        monthly_consumption_kwh,
        solar_generation_kwh,
        tariff_inr_per_kwh=None,
        self_consumption_ratio=None,
        export_credit_inr_per_kwh=None,
        fixed_charge_inr=0
    ):
        if monthly_consumption_kwh < 0 or solar_generation_kwh < 0:
            raise ValueError("Energy values cannot be negative.")

        tariff = (
            tariff_inr_per_kwh
            if tariff_inr_per_kwh is not None
            else self.tariff["energy_charge_inr_per_kwh"]
        )

        fuel_adjustment = self.tariff.get(
            "fuel_adjustment_inr_per_kwh", 0
        )

        duty_pct = self.tariff.get("electricity_duty_pct", 0)

        self_use_ratio = (
            self_consumption_ratio
            if self_consumption_ratio is not None
            else self.solar["self_consumption_ratio"]
        )

        export_rate = (
            export_credit_inr_per_kwh
            if export_credit_inr_per_kwh is not None
            else self.export["default_export_credit_inr_per_kwh"]
        )

        if tariff < 0 or fuel_adjustment < 0 or export_rate < 0:
            raise ValueError("Tariff and credit values cannot be negative.")

        if not 0 <= self_use_ratio <= 1:
            raise ValueError("Self-consumption ratio must be between 0 and 1.")

        if duty_pct < 0 or fixed_charge_inr < 0:
            raise ValueError("Duty and fixed charges cannot be negative.")

        # Estimated direct use of solar electricity.
        direct_solar = min(
            monthly_consumption_kwh,
            solar_generation_kwh * self_use_ratio
        )

        # Remaining household demand supplied by the grid.
        grid_import = max(
            monthly_consumption_kwh - direct_solar,
            0
        )

        # Remaining solar generation assumed to be exported.
        export_energy = max(
            solar_generation_kwh - direct_solar,
            0
        )

        # Simplified avoided variable electricity charges.
        effective_energy_rate = tariff + fuel_adjustment

        avoided_energy_charge = (
            direct_solar * effective_energy_rate
        )

        avoided_duty = (
            avoided_energy_charge * duty_pct / 100
        )

        energy_bill_savings = (
            avoided_energy_charge + avoided_duty
        )

        export_credit = export_energy * export_rate

        total_savings = energy_bill_savings + export_credit

        return {
            "monthly_consumption_kwh": round(monthly_consumption_kwh, 2),
            "monthly_solar_generation_kwh": round(solar_generation_kwh, 2),
            "direct_solar_use_kwh": round(direct_solar, 2),
            "estimated_grid_import_kwh": round(grid_import, 2),
            "estimated_export_kwh": round(export_energy, 2),
            "effective_energy_rate_inr_per_kwh": round(
                effective_energy_rate, 2
            ),
            "avoided_energy_charge_inr": round(
                avoided_energy_charge, 2
            ),
            "avoided_electricity_duty_inr": round(
                avoided_duty, 2
            ),
            "estimated_export_credit_inr": round(
                export_credit, 2
            ),
            "fixed_charge_inr": round(fixed_charge_inr, 2),
            "fixed_charge_savings_inr": 0.0,
            "estimated_total_monthly_savings_inr": round(
                total_savings, 2
            ),
            "estimated_remaining_bill_inr": round(
                grid_import * effective_energy_rate
                * (1 + duty_pct / 100)
                + fixed_charge_inr,
                2
            ),
            "note": (
                "Simplified estimate. Actual bills depend on applicable "
                "BESCOM tariff, billing rules, taxes, adjustments and "
                "the customer's solar settlement agreement."
            )
        }

    def calculate_payback(
        self,
        upfront_cost_inr,
        monthly_savings_inr,
        subsidy_inr=0
    ):
        if upfront_cost_inr < 0 or subsidy_inr < 0:
            raise ValueError("Cost and subsidy cannot be negative.")

        if subsidy_inr > upfront_cost_inr:
            raise ValueError("Subsidy cannot exceed upfront cost.")

        net_cost = upfront_cost_inr - subsidy_inr

        if monthly_savings_inr <= 0:
            return {
                "net_cost_inr": round(net_cost, 2),
                "payback_months": None,
                "payback_years": None,
                "message": "No positive monthly savings. Payback cannot be calculated."
            }

        months = net_cost / monthly_savings_inr

        return {
            "net_cost_inr": round(net_cost, 2),
            "payback_months": round(months, 1),
            "payback_years": round(months / 12, 2),
            "message": (
                "Simple payback estimate; excludes financing, maintenance "
                "and degradation. Subsidy must be independently verified."
            )
        }

    def compare_with_do_nothing(
        self,
        upfront_cost_inr,
        annual_savings_inr,
        years=10
    ):
        if upfront_cost_inr < 0 or annual_savings_inr < 0:
            raise ValueError("Cost and savings cannot be negative.")

        if years <= 0:
            raise ValueError("Years must be positive.")

        cumulative_savings = annual_savings_inr * years

        return {
            "evaluation_years": years,
            "buying_cost_inr": round(upfront_cost_inr, 2),
            "cumulative_savings_inr": round(cumulative_savings, 2),
            "net_financial_benefit_inr": round(
                cumulative_savings - upfront_cost_inr, 2
            ),
            "do_nothing_purchase_cost_inr": 0,
            "note": (
                "Simplified undiscounted comparison; excludes maintenance, "
                "replacement, financing, tariff changes and discounting."
            )
        }


if __name__ == "__main__":

    engine = FinancialEngine()

    generation = engine.estimate_monthly_solar_generation(
        solar_capacity_kwp=2.0
    )

    print("\nCONFIGURATION")
    print("Location:", engine.config["location"])
    print("Financial year:", engine.config["financial_year"])

    print("\nMONTHLY SOLAR GENERATION")
    print(generation, "kWh")

    savings = engine.calculate_monthly_savings(
        monthly_consumption_kwh=250,
        solar_generation_kwh=generation
    )

    print("\nMONTHLY SAVINGS")
    for key, value in savings.items():
        print(f"{key}: {value}")

    payback = engine.calculate_payback(
        upfront_cost_inr=120000,
        monthly_savings_inr=savings[
            "estimated_total_monthly_savings_inr"
        ],
        subsidy_inr=0
    )

    print("\nPAYBACK (NO SUBSIDY ASSUMED)")
    print(payback)

    comparison = engine.compare_with_do_nothing(
        upfront_cost_inr=payback["net_cost_inr"],
        annual_savings_inr=(
            savings["estimated_total_monthly_savings_inr"] * 12
        )
    )

    print("\nBUY VS DO NOTHING")
    print(comparison)
