from app.core.catalogue_engine import CatalogueEngine
from app.core.financial_engine import FinancialEngine
from app.core.recommendation_engine import RecommendationEngine


class SolarDecisionEngine:

    MIN_PV_INVERTER_RATIO = 0.80
    MAX_PV_INVERTER_RATIO = 1.30

    def __init__(self):
        self.catalogue = CatalogueEngine()
        self.finance = FinancialEngine()
        self.recommendations = RecommendationEngine()

    def _pv_review(self, rated_w, pv_capacity_kwp):
        ratio = pv_capacity_kwp * 1000 / float(rated_w)

        if ratio < self.MIN_PV_INVERTER_RATIO:
            status = "LOW_RATIO_REVIEW"

        elif ratio > self.MAX_PV_INVERTER_RATIO:
            status = "HIGH_RATIO_REVIEW"

        else:
            status = "WITHIN_PRELIMINARY_SCREEN"

        return {
            "pv_inverter_ratio": round(ratio, 2),
            "engineering_review": status != "WITHIN_PRELIMINARY_SCREEN",
            "screen_status": status,
            "note": (
                "Illustrative screening band only. Not an OEM limit "
                "or proof of compatibility."
            )
        }

    def _financial_metrics(self, upfront, monthly_savings):
        payback = self.finance.calculate_payback(
            upfront_cost_inr=upfront,
            monthly_savings_inr=monthly_savings
        )

        ten_year = self.finance.compare_with_do_nothing(
            upfront_cost_inr=upfront,
            annual_savings_inr=monthly_savings * 12,
            years=10
        )

        return {
            "payback_years": payback["payback_years"],
            "ten_year_net_benefit_inr": (
                ten_year["net_financial_benefit_inr"]
            )
        }

    def compare_options(
        self,
        monthly_consumption_kwh,
        monthly_bill_inr,
        budget_inr,
        pv_capacity_kwp,
        appliances,
        backup_hours,
        self_consumption_ratio=0.70,
        export_credit_inr_per_kwh=0.0
    ):

        if monthly_consumption_kwh <= 0:
            raise ValueError("Monthly consumption must be positive.")

        if monthly_bill_inr < 0 or budget_inr < 0:
            raise ValueError("Bill and budget cannot be negative.")

        if pv_capacity_kwp <= 0:
            raise ValueError("Solar capacity must be positive.")

        if not 0 <= self_consumption_ratio <= 1:
            raise ValueError("Self-consumption ratio must be between 0 and 1.")

        if export_credit_inr_per_kwh < 0:
            raise ValueError("Export credit cannot be negative.")

        generation = self.finance.estimate_monthly_solar_generation(
            pv_capacity_kwp
        )

        savings_result = self.finance.calculate_monthly_savings(
            monthly_consumption_kwh=monthly_consumption_kwh,
            solar_generation_kwh=generation,
            self_consumption_ratio=self_consumption_ratio,
            export_credit_inr_per_kwh=export_credit_inr_per_kwh
        )

        monthly_savings = min(
            savings_result["estimated_total_monthly_savings_inr"],
            monthly_bill_inr
        )

        options = [{
            "option": "Buy nothing",
            "system": "No purchase",
            "equipment_cost_inr": 0.0,
            "inverter_cost_inr": 0.0,
            "battery_cost_inr": 0.0,
            "pv_kit_cost_inr": 0.0,
            "monthly_savings_inr": 0.0,
            "payback_years": None,
            "ten_year_net_benefit_inr": 0.0,
            "within_budget": True,
            "backup_provided": False,
            "engineering_review": False,
            "pv_inverter_ratio": None,
            "note": "No purchase cost or estimated solar savings."
        }]

        rejected = []
        pv_kit = self.catalogue.get_category("solar_kit").iloc[0]
        pv_kit_price_per_kwp = float(pv_kit["price_inr"])

        # GRID-TIE SOLAR
        grid_tie_products = self.catalogue.get_inverters(
            "grid_tie_solar"
        )

        for _, inverter in grid_tie_products.iterrows():

            maximum_pv = float(inverter["max_pv_wp"])

            if pv_capacity_kwp * 1000 > maximum_pv:
                rejected.append({
                    "sku": inverter["sku"],
                    "reason": (
                        f"Requested PV capacity exceeds catalogue "
                        f"maximum of {maximum_pv:.0f} Wp."
                    )
                })
                continue

            review = self._pv_review(
                inverter["rated_w"],
                pv_capacity_kwp
            )

            cost = self.catalogue.calculate_equipment_cost(
                inverter_sku=inverter["sku"],
                pv_capacity_kwp=pv_capacity_kwp
            )

            upfront = cost["equipment_total_inr"]
            metrics = self._financial_metrics(
                upfront,
                monthly_savings
            )

            options.append({
                "option": "Grid-tie solar",
                "system": inverter["product_name"],
                "inverter_sku": inverter["sku"],
                "equipment_cost_inr": upfront,
                "inverter_cost_inr": cost["inverter_cost_inr"],
                "battery_cost_inr": 0.0,
                "pv_kit_cost_inr": cost["solar_kit_cost_inr"],
                "monthly_savings_inr": round(monthly_savings, 2),
                **metrics,
                "within_budget": upfront <= budget_inr,
                "backup_provided": False,
                **review,
                "note": (
                    "No battery backup. PV kit catalogue description "
                    "includes panels, structure, cabling and installation. "
                    "Verify utility approval, protection and final design."
                )
            })

        # SOLAR HYBRID
        hybrid_error = None

        try:
            hybrid = self.recommendations.recommend_backup_system(
                appliances=appliances,
                backup_hours=backup_hours,
                preferred_system="solar_hybrid",
                pv_capacity_kwp=pv_capacity_kwp
            )

            for item in hybrid["recommendations"]:

                inverter_row = self.catalogue.catalogue[
                    self.catalogue.catalogue["sku"]
                    == item["inverter_sku"]
                ]

                if inverter_row.empty:
                    continue

                inverter = inverter_row.iloc[0]

                review = self._pv_review(
                    inverter["rated_w"],
                    pv_capacity_kwp
                )

                metrics = self._financial_metrics(
                    item["equipment_cost_inr"],
                    monthly_savings
                )

                options.append({
                    "option": "Solar hybrid",
                    "system": (
                        item["inverter_name"] + " + " +
                        item["battery_name"]
                    ),
                    "inverter_sku": item["inverter_sku"],
                    "battery_sku": item["battery_sku"],
                    "equipment_cost_inr": item["equipment_cost_inr"],
                    "inverter_cost_inr": float(inverter["price_inr"]),
                    "battery_cost_inr": (
                        item["equipment_cost_inr"]
                        - float(inverter["price_inr"])
                        - pv_kit_price_per_kwp * pv_capacity_kwp
                    ),
                    "pv_kit_cost_inr": round(
                        pv_kit_price_per_kwp * pv_capacity_kwp, 2
                    ),
                    "battery_usable_kwh": item["battery_usable_kwh"],
                    "compatibility_note": item["compatibility_note"],
                    "monthly_savings_inr": round(monthly_savings, 2),
                    **metrics,
                    "within_budget": (
                        item["equipment_cost_inr"] <= budget_inr
                    ),
                    "backup_provided": True,
                    **review,
                    "note": (
                        "Preliminary battery voltage match. Verify "
                        "chemistry, BMS, charger, current limits, surge "
                        "rating and manufacturer approval."
                    )
                })

        except (ValueError, KeyError) as error:
            hybrid_error = str(error)

        options.sort(
            key=lambda item: (
                not item["within_budget"],
                item["equipment_cost_inr"]
            )
        )

        return {
            "monthly_solar_generation_kwh": generation,
            "monthly_savings_estimate_inr": round(monthly_savings, 2),
            "savings_breakdown": savings_result,
            "financial_assumptions": {
                "self_consumption_ratio": self_consumption_ratio,
                "export_credit_inr_per_kwh": export_credit_inr_per_kwh,
                "subsidy_included": False
            },
            "pv_sizing_screen": {
                "minimum_ratio": self.MIN_PV_INVERTER_RATIO,
                "maximum_ratio": self.MAX_PV_INVERTER_RATIO,
                "status": (
                    "Warning only. Actual compatibility requires "
                    "manufacturer specifications and installer review."
                )
            },
            "options": options,
            "rejected_combinations": rejected,
            "hybrid_error": hybrid_error,
            "important_note": (
                "Indicative comparison, not a quotation. Uses editable "
                "tariff, solar yield and self-consumption assumptions. "
                "PV/inverter ratio is a preliminary review flag, not an "
                "OEM limit. Actual bills, roof conditions, utility "
                "settlement, installation scope, maintenance, degradation, "
                "financing and subsidy eligibility can change results. "
                "Backup reliability is separate from bill savings."
            )
        }


if __name__ == "__main__":

    engine = SolarDecisionEngine()

    result = engine.compare_options(
        monthly_consumption_kwh=300,
        monthly_bill_inr=2500,
        budget_inr=200000,
        pv_capacity_kwp=3.0,
        appliances=[
            {"name": "Fan", "watts": 70, "quantity": 2},
            {"name": "LED", "watts": 12, "quantity": 4},
            {"name": "Router", "watts": 15, "quantity": 1},
            {"name": "Laptop", "watts": 65, "quantity": 1}
        ],
        backup_hours=4
    )

    print("\nSOLAR GENERATION:")
    print(result["monthly_solar_generation_kwh"], "kWh/month")

    print("\nMONTHLY SAVINGS:")
    print("₹", result["monthly_savings_estimate_inr"])

    print("\nOPTIONS:")
    for item in result["options"]:
        print("\n------------------------------")
        for key, value in item.items():
            print(f"{key}: {value}")

    print("\nREJECTED COMBINATIONS:")
    for item in result["rejected_combinations"]:
        print(item)

    print("\nHYBRID ISSUE:", result["hybrid_error"])
    print("\nNOTE:", result["important_note"])
