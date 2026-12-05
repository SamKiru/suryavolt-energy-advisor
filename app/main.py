import sys
from pathlib import Path

# Ensure the project root is available for application imports
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
import streamlit as st
import pandas as pd

from app.core.household_engine import HouseholdRecommendationEngine
from app.core.recommendation_engine import RecommendationEngine
from app.core.decision_engine import SolarDecisionEngine
from app.core.gemini_advisor import GeminiEnergyAdvisor


st.set_page_config(
    page_title="Suryavolt Customer Energy Advisor",
    page_icon="☀️",
    layout="wide"
)


@st.cache_resource
def load_engines():
    return {
        "household": HouseholdRecommendationEngine(),
        "recommendation": RecommendationEngine(),
        "decision": SolarDecisionEngine()
    }


engines = load_engines()


def clear_customer_result():
    for key in (
        "customer_result",
        "customer_result_type",
        "customer_inputs",
        "ai_explanation",
        "ai_explanation_inputs",
        "gemini_chat_history"
    ):
        st.session_state.pop(key, None)


def render_backup_result(result, inputs):
    st.subheader("Backup requirement")

    requirements = result["backup_requirements"]
    c1, c2, c3 = st.columns(3)

    c1.metric("Essential load", f'{requirements["total_load_w"]:.0f} W')
    c2.metric(
        "Preliminary inverter output",
        f'{requirements["recommended_inverter_output_w"]:.0f} W'
    )
    c3.metric(
        "Required usable battery",
        f'{requirements["required_usable_battery_kwh"]:.2f} kWh'
    )

    st.subheader("Home UPS equipment combinations")

    if result["recommendations"]:
        recommendations = pd.DataFrame(result["recommendations"])
        recommendations["Within budget"] = (
            recommendations["equipment_cost_inr"] <= inputs["budget"]
        )

        display_columns = [
            "inverter_name",
            "battery_name",
            "battery_usable_kwh",
            "equipment_cost_inr",
            "Within budget"
        ]

        st.dataframe(
            recommendations[display_columns],
            use_container_width=True,
            hide_index=True
        )

        affordable = recommendations[recommendations["Within budget"]]

        if not affordable.empty:
            best = affordable.sort_values("equipment_cost_inr").iloc[0]
            st.success(
                "Lowest listed equipment cost within budget: "
                f'{best["inverter_name"]} + {best["battery_name"]} — '
                f'₹{best["equipment_cost_inr"]:,.0f}'
            )
        else:
            st.warning(
                "No listed combination fits the available budget. "
                "Reducing essential load or buying nothing may be more appropriate."
            )
    else:
        st.warning(
            "No catalogue combination passed preliminary capacity and "
            "voltage screening."
        )

    st.info(
        "A home UPS provides backup, not automatic electricity bill savings. "
        "Solar payback is not calculated for this backup-only comparison."
    )
    st.warning(result["important_note"])


def render_solar_result(result, inputs):
    st.subheader("Solar financial estimate")

    c1, c2, c3 = st.columns(3)
    c1.metric(
        "Estimated solar generation",
        f'{result["monthly_solar_generation_kwh"]:.1f} kWh/month'
    )
    c2.metric(
        "Estimated monthly bill savings",
        f'₹{result["monthly_savings_estimate_inr"]:,.0f}'
    )
    c3.metric("Solar capacity", f'{inputs["pv_capacity"]:.1f} kWp')

    st.caption(
        "Savings use editable tariff, generation and self-consumption "
        "assumptions. Export credit and subsidy are not automatically applied."
    )

    st.subheader("Compare purchase options")

    options = pd.DataFrame(result["options"])
    options["Budget status"] = options["within_budget"].map(
        {True: "Within budget", False: "Over budget"}
    )
    options["Backup"] = options["backup_provided"].map(
        {True: "Yes", False: "No"}
    )
    options["Engineering review"] = options["engineering_review"].map(
        {True: "Required", False: "Preliminary screen passed"}
    )
    options["Payback"] = options["payback_years"].apply(
        lambda value: "Not applicable" if pd.isna(value) else f"{value:.1f} years"
    )

    display_columns = [
        "option",
        "system",
        "equipment_cost_inr",
        "monthly_savings_inr",
        "Payback",
        "ten_year_net_benefit_inr",
        "Budget status",
        "Backup",
        "Engineering review"
    ]

    st.dataframe(
        options[display_columns],
        use_container_width=True,
        hide_index=True,
        column_config={
            "equipment_cost_inr": st.column_config.NumberColumn(
                "Listed equipment cost", format="₹%.0f"
            ),
            "monthly_savings_inr": st.column_config.NumberColumn(
                "Estimated monthly savings", format="₹%.0f"
            ),
            "ten_year_net_benefit_inr": st.column_config.NumberColumn(
                "10-year net benefit*", format="₹%.0f"
            )
        }
    )

    st.download_button(
        label="Download comparison table (CSV)",
        data=options[display_columns].to_csv(index=False).encode("utf-8-sig"),
        file_name="suryavolt_customer_comparison.csv",
        mime="text/csv",
        use_container_width=True
    )

    st.caption(
        "*Simplified estimate: ten years of unchanged monthly savings minus "
        "listed upfront equipment cost. It excludes financing, maintenance, "
        "degradation, replacements and other unlisted project costs."
    )

    # Do not call the cheapest affordable product the best recommendation.
    # A purchase is financially attractive in this simplified model only
    # when its 10-year net benefit is positive.
    purchase_options = options[options["option"] != "Buy nothing"]
    eligible = purchase_options[
        (purchase_options["within_budget"] == True)
        & (purchase_options["ten_year_net_benefit_inr"] > 0)
    ]

    if inputs["decision_goal"] == "Reduce bill + get backup":
        eligible = eligible[eligible["backup_provided"] == True]

    if not eligible.empty:
        best = eligible.sort_values(
            "ten_year_net_benefit_inr", ascending=False
        ).iloc[0]
        st.success(
            "Best positive 10-year financial case among eligible options: "
            f'{best["system"]} — estimated net benefit '
            f'₹{best["ten_year_net_benefit_inr"]:,.0f}.'
        )
    elif inputs["decision_goal"] == "Reduce bill + get backup":
        st.warning(
            "No option currently meets the selected backup requirement, "
            "budget and positive 10-year financial test together. Buying "
            "nothing is financially preferable under these assumptions. "
            "A hybrid system may still be considered for resilience, but "
            "not presented as a positive bill-savings investment."
        )
    else:
        st.warning(
            "No affordable purchase has a positive estimated 10-year net "
            "benefit under the current assumptions. Buying nothing is "
            "financially preferable in this simplified comparison."
        )

    st.subheader("Important engineering checks")
    review_options = options[options["engineering_review"] == True]

    if not review_options.empty:
        st.warning(
            "Some combinations require installer/manufacturer review of "
            "the PV-to-inverter ratio. This is an illustrative screening "
            "flag, not a confirmed equipment incompatibility."
        )
        st.dataframe(
            review_options[["system", "pv_inverter_ratio", "screen_status"]],
            use_container_width=True,
            hide_index=True
        )

    if result["rejected_combinations"]:
        with st.expander("Combinations excluded by catalogue limits"):
            st.dataframe(
                pd.DataFrame(result["rejected_combinations"]),
                use_container_width=True,
                hide_index=True
            )

    if result["hybrid_error"]:
        st.warning(
            "Hybrid options could not be generated: " + result["hybrid_error"]
        )

    st.warning(result["important_note"])


st.title("☀️ Suryavolt Customer Energy Advisor")
st.markdown(
    "An evidence-led household energy advisor that compares backup, "
    "rooftop solar, solar-plus-backup and buying nothing."
)
st.info(
    "Indicative decision support, not a final quotation. Confirm actual "
    "bills, equipment compatibility, roof conditions, utility approvals "
    "and applicable subsidy before purchase."
)

tab_customer, tab_households, tab_method = st.tabs(
    ["Customer Recommendation", "Monitored Households", "Methodology & Assumptions"]
)


# ============================================================
# CUSTOMER RECOMMENDATION
# ============================================================

with tab_customer:
    st.header("1. Understand the household")
    col1, col2 = st.columns(2)

    with col1:
        monthly_bill = st.number_input(
            "Monthly electricity bill (₹)", min_value=0, value=2000, step=100
        )
        monthly_consumption = st.number_input(
            "Monthly electricity consumption (kWh)",
            min_value=1.0, value=250.0, step=10.0
        )
        budget = st.number_input(
            "Available purchase budget (₹)",
            min_value=0, value=100000, step=5000
        )

    with col2:
        decision_goal = st.selectbox(
            "What does the household need?",
            ["Backup only", "Reduce electricity bill", "Reduce bill + get backup"]
        )
        roof_available = st.selectbox(
            "Usable rooftop availability", ["Unknown", "No", "Yes"]
        )
        backup_hours = st.number_input(
            "Desired backup duration (hours)",
            min_value=0.5, max_value=24.0, value=4.0, step=0.5
        )

    needs_solar = decision_goal != "Backup only"
    needs_backup = decision_goal != "Reduce electricity bill"
    pv_capacity = 0.0

    if needs_solar:
        st.subheader("2. Rooftop solar requirements")
        pv_capacity = st.number_input(
            "Proposed solar capacity (kWp)",
            min_value=0.1, max_value=6.0, value=3.0, step=0.1
        )
        self_consumption_ratio = st.slider(
            "Estimated share of solar generation used directly (%)",
            min_value=0, max_value=100, value=70, step=5
        ) / 100
        st.caption(
            "This is an editable planning assumption. Actual self-use "
            "depends on when the household consumes electricity."
        )
    else:
        self_consumption_ratio = 0.70

    st.subheader("3. Essential appliances")
    st.caption(
        "Select the appliances that must operate during a power cut. "
        "The same load is used for preliminary hybrid backup sizing."
    )

    appliance_rows = []
    appliance_names = [
        "Fan", "LED light", "Television", "Router", "Laptop", "Refrigerator"
    ]
    default_watts = [70, 12, 100, 15, 65, 180]

    for index, appliance in enumerate(appliance_names):
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            selected = st.checkbox(
                appliance, value=index < 4, key=f"appliance_{index}"
            )
        with c2:
            quantity = st.number_input(
                "Quantity", min_value=1, max_value=20, value=1,
                key=f"quantity_{index}"
            )
        with c3:
            watts = st.number_input(
                "Watts per unit", min_value=1, max_value=5000,
                value=default_watts[index], key=f"watts_{index}"
            )
        if selected:
            appliance_rows.append({
                "name": appliance, "watts": watts, "quantity": quantity
            })

    total_load = sum(
        item["watts"] * item["quantity"] for item in appliance_rows
    )
    st.metric("Selected essential appliance load", f"{total_load:,.0f} W")
    st.caption(
        "Wattages are editable estimates. Verify appliance nameplates "
        "and motor starting surge before selecting equipment."
    )

    # Store a complete fingerprint of the current form. If any input changes,
    # an old result is discarded and cannot be shown for the new household.
    current_inputs = {
        "monthly_bill": monthly_bill,
        "monthly_consumption": monthly_consumption,
        "budget": budget,
        "roof_available": roof_available,
        "decision_goal": decision_goal,
        "backup_hours": backup_hours,
        "pv_capacity": pv_capacity,
        "self_consumption_ratio": self_consumption_ratio,
        "appliances": appliance_rows
    }

    if (
        "customer_inputs" in st.session_state
        and st.session_state["customer_inputs"] != current_inputs
    ):
        clear_customer_result()

    st.divider()
    generate = st.button(
        "Compare Household Options", type="primary", use_container_width=True
    )

    if generate:
        # Clear first, so an invalid new request can never leave old results.
        clear_customer_result()

        if needs_backup and not appliance_rows:
            st.error("Select at least one essential appliance.")

        elif needs_solar and roof_available != "Yes":
            st.warning(
                "No rooftop solar recommendation was generated because "
                "usable rooftop availability is not confirmed."
            )

            # If backup is also needed, still provide a UPS-only alternative.
            # It must not be presented as reducing the electricity bill.
            if needs_backup and appliance_rows:
                try:
                    backup_result = engines["recommendation"].recommend_backup_system(
                        appliances=appliance_rows,
                        backup_hours=backup_hours,
                        preferred_system="home_ups",
                        pv_capacity_kwp=0
                    )
                    st.session_state["customer_result"] = backup_result
                    st.session_state["customer_result_type"] = "roof_blocked_backup"
                    st.session_state["customer_inputs"] = current_inputs
                except (ValueError, KeyError) as error:
                    st.error(f"Unable to generate backup alternative: {error}")

        else:
            try:
                if needs_solar:
                    result = engines["decision"].compare_options(
                        monthly_consumption_kwh=monthly_consumption,
                        monthly_bill_inr=monthly_bill,
                        budget_inr=budget,
                        pv_capacity_kwp=pv_capacity,
                        appliances=appliance_rows,
                        backup_hours=backup_hours,
                        self_consumption_ratio=self_consumption_ratio,
                        export_credit_inr_per_kwh=0.0
                    )
                    result_type = "solar"
                else:
                    result = engines["recommendation"].recommend_backup_system(
                        appliances=appliance_rows,
                        backup_hours=backup_hours,
                        preferred_system="home_ups",
                        pv_capacity_kwp=0
                    )
                    result_type = "backup"

                st.session_state["customer_result"] = result
                st.session_state["customer_result_type"] = result_type
                st.session_state["customer_inputs"] = current_inputs

            except (ValueError, KeyError) as error:
                clear_customer_result()
                st.error(f"Unable to generate comparison: {error}")

    # Display only results generated from exactly the current form inputs.
    if (
        "customer_result" in st.session_state
        and st.session_state.get("customer_inputs") == current_inputs
    ):
        result = st.session_state["customer_result"]
        result_type = st.session_state["customer_result_type"]
        inputs = st.session_state["customer_inputs"]

        st.divider()
        st.header("4. Household decision results")
        st.metric("Available budget", f'₹{inputs["budget"]:,.0f}')

        if result_type == "solar":
            render_solar_result(result, inputs)

        elif result_type == "roof_blocked_backup":
            st.warning(
                "Rooftop solar is unavailable or unconfirmed. The following "
                "is a backup-only alternative; it does not reduce the "
                "electricity bill."
            )
            render_backup_result(result, inputs)

        else:
            render_backup_result(result, inputs)

        # Gemini explains Python-calculated results.
        st.divider()
        st.subheader("AI Energy Advisor")
        st.caption(
            "Get a plain-language explanation of the calculated "
            "recommendations, financial trade-offs and engineering checks."
        )

        if st.button(
            "Generate AI explanation",
            type="primary",
            use_container_width=True,
            key="generate_gemini_explanation"
        ):
            try:
                with st.spinner(
                    "Gemini is analysing the calculated household results..."
                ):
                    advisor = GeminiEnergyAdvisor()
                    explanation = advisor.explain_customer_result(
                        inputs=inputs,
                        result=result,
                        result_type=result_type
                    )

                    st.session_state["ai_explanation"] = explanation
                    st.session_state["ai_explanation_inputs"] = inputs

            except Exception as error:
                st.error(
                    "AI explanation unavailable. Your calculated results "
                    "are still valid. Details: "
                    f"{type(error).__name__}: {error}"
                )

        if (
            st.session_state.get("ai_explanation")
            and st.session_state.get("ai_explanation_inputs") == inputs
        ):
            st.markdown(st.session_state["ai_explanation"])

        st.caption(
            "AI explanations are informational. Equipment sizing, prices, "
            "savings and payback are calculated separately by the "
            "deterministic Python engines."
        )

        # Interactive customer Q&A.
        st.divider()
        st.subheader("?? Chat with your AI Energy Advisor")
        st.write(
            "Ask questions about your household assessment, equipment "
            "choices, backup sizing or financial comparison."
        )

        if "gemini_chat_history" not in st.session_state:
            st.session_state["gemini_chat_history"] = []

        for message in st.session_state["gemini_chat_history"]:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        question = st.chat_input(
            "Ask something about your energy recommendation...",
            key="gemini_customer_question"
        )

        if question:
            st.session_state["gemini_chat_history"].append({
                "role": "user",
                "content": question
            })

            with st.chat_message("user"):
                st.markdown(question)

            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    try:
                        advisor = GeminiEnergyAdvisor()
                        answer = advisor.answer_question(
                            inputs=inputs,
                            result=result,
                            result_type=result_type,
                            history=st.session_state["gemini_chat_history"][:-1],
                            question=question
                        )
                    except Exception as error:
                        answer = (
                            "I'm temporarily unable to connect to the AI "
                            "advisor. Your calculated results remain "
                            "available above."
                        )
                        print(
                            f"Gemini chat interface error: "
                            f"{type(error).__name__}: {error}"
                        )

                    st.markdown(answer)

            st.session_state["gemini_chat_history"].append({
                "role": "assistant",
                "content": answer
            })

        st.divider()
        st.subheader("Customer inputs used")
        st.write(f'- Monthly bill: ₹{inputs["monthly_bill"]:,.0f}')
        st.write(
            f'- Monthly consumption: {inputs["monthly_consumption"]:.1f} kWh'
        )
        st.write(f'- Budget: ₹{inputs["budget"]:,.0f}')
        st.write(f'- Rooftop availability: {inputs["roof_available"]}')
        st.write(f'- Decision goal: {inputs["decision_goal"]}')


# ============================================================
# REAL MONITORED HOUSEHOLDS
# ============================================================

with tab_households:
    st.header("Real monitored household examples")
    st.caption(
        "These are three actual monitored installations from the provided "
        "telemetry dataset, not synthetic customer profiles."
    )

    household_ids = ["SV-0045", "SV-0034", "SV-0003"]

    for device_id in household_ids:
        profile = engines["household"].assess(device_id)

        with st.expander(
            f'{profile["device_id"]} — {profile["area"]} — '
            f'{profile["system_type"]}',
            expanded=True
        ):
            c1, c2, c3 = st.columns(3)
            c1.metric("Model", profile["model"])
            c2.metric(
                "Telemetry coverage", f'{profile["telemetry_coverage_pct"]:.2f}%'
            )
            c3.metric(
                "Daily measured load",
                (
                    f'{profile["daily_load_kwh"]} kWh'
                    if profile["daily_load_kwh"] is not None
                    else "Not available"
                )
            )

            st.write("Daily measured PV generation:", profile["daily_pv_kwh"])
            for recommendation in profile["recommendations"]:
                st.write(f"- {recommendation}")

            st.caption(
                "Historical telemetry estimates are not equivalent to a "
                "customer's electricity bill. Household bills, budgets, "
                "appliance inventories and roof availability are not "
                "available in this dataset."
            )


# ============================================================
# METHODOLOGY
# ============================================================

with tab_method:
    st.header("Methodology and assumptions")

    st.subheader("Equipment screening")
    st.write(
        "- Inverter continuous output is screened against 125% of the "
        "selected essential appliance load."
    )
    st.write(
        "- Battery sizing uses catalogue usable kWh and an assumed inverter "
        "efficiency and usable battery fraction."
    )
    st.write(
        "- Nominal voltage matching is preliminary. Chemistry, BMS, charger "
        "settings, current limits, surge capability and manufacturer approval "
        "must be checked."
    )
    st.write(
        "- Catalogue maximum PV input is treated as a hard screening limit. "
        "The illustrative PV-to-inverter ratio is a warning for engineering "
        "review, not an OEM specification."
    )

    st.subheader("Financial model")
    st.write(
        "- Solar generation uses editable daily-yield and performance-ratio "
        "assumptions."
    )
    st.write(
        "- Savings estimate includes direct solar self-consumption and the "
        "configured tariff/duty assumptions."
    )
    st.write(
        "- Export credit defaults to zero until the customer's applicable "
        "BESCOM settlement agreement is confirmed."
    )
    st.write("- Fixed charges are not treated as avoided savings.")
    st.write(
        "- Subsidy is not automatically deducted. Eligibility and current "
        "scheme conditions must be checked."
    )
    st.write(
        "- The 10-year net benefit is a simplified comparison, not a "
        "discounted cash-flow or lifecycle-cost calculation."
    )

    st.subheader("Catalogue cost scope")
    st.write(
        "- The PV kit catalogue description includes panels, structure, "
        "cabling and installation and is priced per kWp."
    )
    st.write(
        "- Additional inverter/battery integration, approvals, protection "
        "equipment, wiring changes and other unlisted project costs may "
        "still apply. Confirm the vendor's exact scope."
    )

    st.subheader("Data limitations")
    st.write(
        "- Monitored households are a small sample, not a representative "
        "survey of Bengaluru households."
    )
    st.write("- Inverter telemetry is not a substitute for an electricity bill.")
    st.write(
        "- Grid-tie installations do not provide whole-house load telemetry "
        "in this dataset."
    )
    st.write(
        "- Telemetry gaps, missing sensor fields and historical fault records "
        "limit conclusions about current customer conditions."
    )

    st.subheader("Decision principle")
    st.success(
        "Buying nothing remains a valid recommendation when the customer's "
        "budget, requirements, roof or financial case does not justify a purchase."
    )
    st.caption(
        "This application is a preliminary decision-support prototype, not "
        "an electrical design, guaranteed savings calculator or final sales quotation."
    )
