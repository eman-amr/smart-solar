"""
test_automaton.py - automatic checks of the controller, energy model and day
Run:  python -m pytest -q
"""
import pytest

from controller import (controller_step, next_state, SOC_LOW, SOC_RECOVER, TEMP_HIGH,
                        TEMP_RECOVER, SHED_SOC, SHED_HYST)
from energy_model import simulate_energy, efficiency, CHARGE_EFFICIENCY
from metrics import time_to_empty
from profiles import load_at, solar_at, clock_hour, PV_PEAK
from simulation import run_simulation


# ---------- Guards & transitions ----------

def test_basic_modes():
    assert next_state("IDLE", 800, 300, 50, 30) == "CHARGING"
    assert next_state("CHARGING", 100, 300, 50, 30) == "DISCHARGING"
    assert next_state("CHARGING", 300, 300, 50, 30) == "IDLE"
    assert next_state("CHARGING", 800, 300, 100, 30) == "IDLE"      # full


def test_emergency_and_hysteresis():
    assert next_state("DISCHARGING", 100, 300, 50, TEMP_HIGH + 1) == "EMERGENCY"
    assert next_state("DISCHARGING", 100, 300, SOC_LOW - 1, 30) == "EMERGENCY"
    # between TEMP_RECOVER and TEMP_HIGH: stays in emergency (hysteresis)
    assert next_state("EMERGENCY", 100, 300, 50, TEMP_RECOVER + 2) == "EMERGENCY"
    assert next_state("EMERGENCY", 100, 300, 50, TEMP_RECOVER) == "DISCHARGING"
    # SOC between SOC_LOW and SOC_RECOVER: still emergency
    assert next_state("EMERGENCY", 100, 300, (SOC_LOW + SOC_RECOVER) / 2, 30) == "EMERGENCY"
    # solar back: recover even with low SOC
    assert next_state("EMERGENCY", 500, 300, SOC_LOW - 5, 30) == "CHARGING"


def test_load_shed_enter_and_leave():
    # no load split -> never sheds (old behaviour kept)
    assert next_state("DISCHARGING", 100, 500, SHED_SOC - 5, 30) == "DISCHARGING"
    # with a split
    assert next_state("DISCHARGING", 100, 500, SHED_SOC - 1, 30, critical=200) == "LOAD_SHED"
    assert next_state("DISCHARGING", 100, 500, SHED_SOC + 1, 30, critical=200) == "DISCHARGING"
    # hysteresis: stays shedding until shed_soc + SHED_HYST
    assert next_state("LOAD_SHED", 100, 500, SHED_SOC + 2, 30, critical=200) == "LOAD_SHED"
    assert next_state("LOAD_SHED", 100, 500, SHED_SOC + SHED_HYST, 30, critical=200) == "DISCHARGING"
    # sun is back -> charging, loads restored
    assert next_state("LOAD_SHED", 600, 500, SHED_SOC - 5, 30, critical=200) == "CHARGING"
    # emergency still wins
    assert next_state("LOAD_SHED", 100, 500, SOC_LOW - 1, 30, critical=200) == "EMERGENCY"
    # reserve threshold
    assert next_state("DISCHARGING", 100, 500, 55, 30, critical=200, shed_soc=60) == "LOAD_SHED"


def test_load_shed_only_feeds_critical():
    r = controller_step("DISCHARGING", 0, 500, SHED_SOC - 5, 30, critical=200)
    assert r["mode"] == "LOAD_SHED"
    assert r["shed_load"] == 300
    assert r["discharging_power"] == pytest.approx(200)
    assert r["house_load"] == 500


def test_emergency_isolates_battery():
    r = controller_step("DISCHARGING", 0, 400, 50, 60, critical=200)
    assert r["mode"] == "EMERGENCY"
    assert r["charging_power"] == 0 and r["discharging_power"] == 0
    assert r["battery_soc"] == 50


# ---------- Energy model ----------

@pytest.mark.parametrize("solar,load,soc", [(800, 300, 50), (0, 900, 3), (900, 0, 99.99), (0, 0, 0)])
def test_soc_stays_in_range(solar, load, soc):
    r = simulate_energy(solar, load, soc, 30)
    assert 0 <= r["battery_soc"] <= 100


def test_temperature_lowers_efficiency():
    assert efficiency(CHARGE_EFFICIENCY, 25) == CHARGE_EFFICIENCY
    assert efficiency(CHARGE_EFFICIENCY, 45) < CHARGE_EFFICIENCY
    assert efficiency(CHARGE_EFFICIENCY, 0) < CHARGE_EFFICIENCY


def test_time_to_empty():
    assert time_to_empty(50, 0, 30) is None
    hours = time_to_empty(50, 350, 30)       # (50-15)% of 2 kWh = 700 Wh * 0.95 / 350 W
    assert hours == pytest.approx(700 * 0.95 / 350)


# ---------- Day profile ----------

def test_day_profile():
    assert clock_hour(0) == 6                  # sim starts at 06:00
    assert solar_at(6 * 60) == PV_PEAK         # noon, clear sky
    assert solar_at(14 * 60) == 0              # 20:00
    assert solar_at(6 * 60, None, 0.8) == round(PV_PEAK * 0.2)  # cloudy noon
    total, crit = load_at(20)
    assert crit < total


def test_full_day_energy_balance():
    df = run_simulation()
    dt = 1 / 60
    house = df["house_load"].sum() * dt
    served = (df["solar_to_house"] + df["discharging_power"] + df["unmet_load"] + df["shed_load"]).sum() * dt
    assert house == pytest.approx(served, abs=1e-6)
    assert df["battery_soc"].between(0, 100).all()
    assert df.loc[df["mode"] == "EMERGENCY", "charging_power"].eq(0).all()


# ---------- Thermostat (Question 2: no reset) ----------

from thermal import simulate as thermo_sim, thermostat_step


def test_thermostat_cycle_and_no_reset():
    temps = [s for _, _, s, _ in thermo_sim(40)]
    assert temps[:5] == [18, 19, 20, 21, 22]           # heating +1
    assert temps[5] == 21.5                              # cooling -0.5 from 22 (no reset)
    assert temps[12] == 18 and temps[16] == 22           # period 12
    with_a = [s for _, _, s, _ in thermo_sim(30, a_times=[20])]
    assert with_a[20] == 20 and with_a[21] == 21         # a: heats again from 20, not from 18


def test_thermostat_override_guard():
    # question model: a at 22 sends it back to heating -> above 22
    mode, s, ev = thermostat_step("COOLING", 22.0, a=True, safe_override=False)
    assert mode == "HEATING" and s > 22
    # project model ignores a when already at 22
    mode, s, ev = thermostat_step("COOLING", 22.0, a=True)
    assert mode == "COOLING"


# ---------- Timed automaton (traffic-light question) ----------

from appliance import replay


def test_traffic_light_question():
    rows, _ = replay([40, 100, 140, 225, 330])
    assert [w for _, w, _ in rows] == [0, 4, 0, 4, 4]


def test_pending_keeps_clock():
    rows, _ = replay([60, 70])       # green from 55: x = 5 < 20 -> PENDING until x = 20 (t = 75), red at 79
    assert [w for _, w, _ in rows] == [19, 9]


# ---------- ML, grid, verification ----------

import numpy as np

import forecast_ml
from metrics import summarize
from verification import run_all


def test_ml_learns_a_profile():
    base = np.array([100] * 6 + [250] * 12 + [300] * 6, dtype=float)
    days = [("run", base * f) for f in (1.0, 1.1, 0.95, 1.05, 1.0)]
    model = forecast_ml.train(days)
    pred = forecast_ml.predict(model)
    assert model["mae_w"] is not None
    assert abs(pred.sum() - base.sum()) / base.sum() < 0.15


def test_grid_bill():
    df = run_simulation()
    df["grid_import"] = df["unmet_load"] + df["shed_load"]
    df["grid_export"] = df["excess_solar"]
    s = summarize(df, 2.0, 1.0)
    assert s["covered"] == pytest.approx(100)
    assert s["bill"] == pytest.approx(s["import_wh"] / 1000 * 2 - s["export_wh"] / 1000 * 1)


def test_verification_all_pass():
    res = run_all()
    rules = res["energy"] + res["reach"] + res["thermal"] + res["timed"]
    bad = [r["rule"] for r in rules if r["violations"] and not r.get("expected_weakness")]
    assert bad == []
