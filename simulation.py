"""
simulation.py - 24-hour offline simulation (no dashboard)

Uses the SAME controller (hybrid automaton) and the SAME day profile as
the dashboard's Auto day mode, so both give the same modes and numbers.
Saves simulation_results.csv and prints an energy report.

Run:  python simulation.py            (sunny day, clear sky)
      python simulation.py --cloudy   (cloudy day + reserve for tomorrow)
"""
import sys

import pandas as pd

from controller import controller_step, SHED_SOC, SHED_SOC_RESERVE
from energy_model import BATTERY_CAPACITY
from metrics import summarize
from profiles import clock_hour, load_at, solar_at

TARIFF = 2.0           # EGP / kWh: put your real tariff here


def run_simulation(cloud_factor=0.0, reserve=False, temperature=30, start_soc=50.0, minutes=24 * 60):

    soc = start_soc
    mode = "IDLE"
    shed_soc = SHED_SOC_RESERVE if reserve else SHED_SOC
    results = []

    for minute in range(minutes):
        hour = clock_hour(minute)
        solar = solar_at(minute, None, cloud_factor)
        load, critical = load_at(hour)

        r = controller_step(mode, solar, load, soc, temperature, critical, shed_soc)
        mode, soc = r["mode"], r["battery_soc"]

        r["minute"] = minute + 1
        r["hour"] = round(hour, 2)
        results.append(r)

    df = pd.DataFrame(results).drop(columns=["reason"])
    df.to_csv("simulation_results.csv", index=False)
    return df


def report(df, start_soc):
    dt = 1 / 60
    s = summarize(df, TARIFF)

    print("\n===== SMART SOLAR SYSTEM REPORT =====")
    print("Simulation steps:", len(df))

    print("\n--- Energy Summary ---")
    print("Total Solar Energy:", round(s["solar_wh"], 2), "Wh")
    print("Total House Consumption:", round(s["load_wh"], 2), "Wh")
    print("Direct Solar Energy:", round(df["solar_to_house"].sum() * dt, 2), "Wh")
    print("Battery Charging Energy:", round(df["charging_power"].sum() * dt, 2), "Wh")
    print("Battery Supplied Energy:", round(df["discharging_power"].sum() * dt, 2), "Wh")
    print("Unmet Energy:", round(s["unmet_wh"], 2), "Wh")
    print("Shed (non-critical) Energy:", round(s["shed_wh"], 2), "Wh")
    print("Excess Solar Energy:", round(df["excess_solar"].sum() * dt, 2), "Wh")
    print(f"Load covered: {s['covered']:.1f} %   Money saved: {s['saved']:.2f} EGP")

    print("\n--- Battery Summary ---")
    print("Initial Battery SOC:", start_soc, "%")
    print("Final Battery SOC:", round(df["battery_soc"].iloc[-1], 2), "%")
    print(f"Battery health: {s['soh']:.3f} % ({s['cycles']:.2f} equivalent cycles)")

    print("\n--- Operating Modes (same automaton as the dashboard) ---")
    print(df["mode"].value_counts().to_string())

    # House energy balance: every Wh of load is served, unmet or shed
    served = (df["solar_to_house"] + df["discharging_power"] + df["unmet_load"] + df["shed_load"]).sum() * dt
    house_diff = s["load_wh"] - served

    # Solar energy balance: solar goes to the house, the battery or is wasted
    solar_diff = s["solar_wh"] - (df["solar_to_house"] + df["charging_power"] + df["excess_solar"]).sum() * dt

    # Battery energy balance (uses the real, temperature-dependent efficiency)
    e0 = start_soc / 100 * BATTERY_CAPACITY
    e1 = df["battery_soc"].iloc[-1] / 100 * BATTERY_CAPACITY
    batt_diff = e0 + df["energy_in"].sum() - df["energy_out"].sum() - e1

    print("\n--- Energy Balance Validation (should all be ~0) ---")
    print("House Energy Difference:", round(house_diff, 4), "Wh")
    print("Solar Energy Difference:", round(solar_diff, 4), "Wh")
    print("Battery Energy Difference:", round(batt_diff, 4), "Wh")

    print("\nResults saved to simulation_results.csv")
    return house_diff, solar_diff, batt_diff


if __name__ == "__main__":
    cloudy = "--cloudy" in sys.argv
    start = 50.0
    data = run_simulation(cloud_factor=0.8 if cloudy else 0.0, reserve=cloudy, start_soc=start)
    report(data, start)
