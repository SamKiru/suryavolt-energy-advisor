import pandas as pd
from pathlib import Path


class HouseholdRecommendationEngine:

    def __init__(self, household_path=None):

        if household_path is None:
            household_path = (
                Path(__file__).resolve().parents[1]
                / "data"
                / "households.csv"
            )

        self.households = pd.read_csv(household_path)

    def get_household(self, device_id):

        result = self.households[
            self.households["device_id"] == device_id
        ]

        if result.empty:
            raise ValueError(f"Unknown household: {device_id}")

        return result.iloc[0]

    def assess(self, device_id):

        h = self.get_household(device_id)

        recommendations = []

        if pd.notna(h["avg_daily_load_kwh"]):
            load_text = (
                f"{h['avg_daily_load_kwh']:.2f} kWh/day"
            )
        else:
            load_text = "Unavailable"

        if pd.notna(h["avg_daily_pv_kwh"]):
            pv_text = (
                f"{h['avg_daily_pv_kwh']:.2f} kWh/day"
            )
        else:
            pv_text = "Unavailable"

        if h["system_type"] == "grid_tie_solar":

            recommendations.append(
                "Review solar generation and applicable export settlement."
            )

            if pd.isna(h["avg_daily_load_kwh"]):
                recommendations.append(
                    "Obtain household consumption from BESCOM bills "
                    "or a whole-home energy meter before calculating savings."
                )

        elif h["system_type"] == "solar_hybrid":

            recommendations.append(
                "Review household load against solar generation "
                "and battery charging patterns."
            )

            if pd.notna(h["avg_daily_load_kwh"]) and pd.notna(
                h["avg_daily_pv_kwh"]
            ):

                if h["avg_daily_pv_kwh"] < h["avg_daily_load_kwh"]:
                    recommendations.append(
                        "Solar generation is below measured daily load. "
                        "Assess daytime usage, grid imports and roof suitability "
                        "before considering additional PV."
                    )

        elif h["system_type"] == "home_ups":

            recommendations.append(
                "Review backup runtime, battery health and load profile."
            )

            recommendations.append(
                "Solar suitability cannot be inferred from home UPS "
                "telemetry alone."
            )

        if h["overall_coverage_pct"] < 95:
            recommendations.append(
                "Investigate telemetry completeness before making "
                "a strong recommendation."
            )
        else:
            recommendations.append(
                "Telemetry coverage is high, but missing fields "
                "must remain explicitly unavailable."
            )

        return {
            "device_id": h["device_id"],
            "area": h["area"],
            "system_type": h["system_type"],
            "model": h["model"],
            "daily_load_kwh": load_text,
            "daily_pv_kwh": pv_text,
            "telemetry_coverage_pct": h["overall_coverage_pct"],
            "recommendations": recommendations
        }


if __name__ == "__main__":

    engine = HouseholdRecommendationEngine()

    for device_id in ["SV-0003", "SV-0034", "SV-0045"]:

        result = engine.assess(device_id)

        print("\n" + "=" * 65)
        print("HOUSEHOLD:", result["device_id"])
        print("=" * 65)

        for key, value in result.items():

            if key == "recommendations":
                print("\nRECOMMENDATIONS:")
                for recommendation in value:
                    print("-", recommendation)

            else:
                print(f"{key}: {value}")
