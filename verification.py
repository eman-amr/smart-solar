"""
verification.py - Safety checks of the three automata

Exhaustive testing over a grid of inputs: every mode x solar x load x
critical share x SOC x temperature x shed level is run through the
controller and every safety rule is checked. The SOC and temperature grids
include the values exactly on and next to every guard (15, 20, 40, 45, 50...).
Then reachability (which modes and transitions can happen) and the
thermostat / timed-automaton properties.
"""
import itertools
import random

from appliance import T_CHECK, T_MIN_GREEN, T_RUN, replay, ta_step
from controller import (STATES, SHED_HYST, SHED_SOC, SHED_SOC_RESERVE, SOC_LOW, SOC_RECOVER,
                        TEMP_HIGH, TEMP_RECOVER, controller_step, next_state)
from energy_model import MAX_CHARGE_POWER, MAX_DISCHARGE_POWER
from thermal import RATE_COOL, RATE_HEAT, S_HIGH, S_LOW, simulate as thermo_sim

EPS = 1e-6

SOLARS = [0, 100, 250, 400, 600, 900, 1500]
LOADS = [0, 100, 250, 400, 600, 900, 1500]
CRIT_SHARES = [0.3, 0.6, 1.0]
SOCS = [0, 5, 14.9, 15, 17, 19.9, 20, 30, 39.9, 40, 44.9, 45, 59.9, 60, 64.9, 65, 80, 99.9, 100]
TEMPS = [0, 10, 30, 45, 46, 50, 51, 70]
SHEDS = [SHED_SOC, SHED_SOC_RESERVE]

# Edges drawn in the dashboard's automaton diagram (plus self-loops)
DIAGRAM_EDGES = {
    ("IDLE", "CHARGING"), ("CHARGING", "IDLE"), ("CHARGING", "DISCHARGING"),
    ("DISCHARGING", "CHARGING"), ("IDLE", "DISCHARGING"), ("DISCHARGING", "LOAD_SHED"),
    ("LOAD_SHED", "DISCHARGING"), ("LOAD_SHED", "EMERGENCY"), ("EMERGENCY", "LOAD_SHED"),
    ("IDLE", "EMERGENCY"), ("EMERGENCY", "CHARGING"), ("LOAD_SHED", "CHARGING"),
}


def _rule(name, desc):
    return {"rule": name, "description": desc, "checked": 0, "violations": 0, "example": ""}


def check_energy():
    rules = {k: _rule(*v) for k, v in {
        "soc_range": ("SOC stays in [0, 100] %", "After every step the battery is never below empty or above full."),
        "emerg_iso": ("EMERGENCY isolates the battery", "In S4 there is no charging, no discharging and the SOC does not move."),
        "temp_trip": ("T > 50 °C always means EMERGENCY", "Whatever the other inputs and the previous mode."),
        "low_trip": ("SOC < 15 % and no sun always means EMERGENCY", "The battery is never drained below the trip level."),
        "house": ("House power balance", "load = solar to house + battery + unmet + shed, every minute."),
        "solar": ("Solar power balance", "solar = solar to house + charging + wasted."),
        "limits": ("Power limits respected", f"charge ≤ {MAX_CHARGE_POWER} W, discharge ≤ {MAX_DISCHARGE_POWER} W."),
        "shed_crit": ("LOAD SHED feeds only the critical load", "Discharge power is never more than the critical load."),
        "no_chatter": ("No chattering (fixed point)", "With the same inputs, the next step stays in the same mode."),
        "hyst": ("Hysteresis bands work", "Between 15–20 % SOC or 45–50 °C the mode depends on where the system came from."),
    }.items()}

    def hit(key, ok, example):
        r = rules[key]
        r["checked"] += 1
        if not ok:
            r["violations"] += 1
            if not r["example"]:
                r["example"] = example

    for prev, solar, load, share, soc, temp, shed in itertools.product(
            STATES, SOLARS, LOADS, CRIT_SHARES, SOCS, TEMPS, SHEDS):
        crit = round(load * share)
        r = controller_step(prev, solar, load, soc, temp, crit, shed)
        ex = f"prev={prev}, PV={solar}, L={load}, crit={crit}, SOC={soc}, T={temp}, shed={shed}"
        m = r["mode"]

        hit("soc_range", -EPS <= r["battery_soc"] <= 100 + EPS, ex)
        if m == "EMERGENCY":
            hit("emerg_iso", r["charging_power"] == 0 and r["discharging_power"] == 0
                and r["battery_soc"] == soc, ex)
        if temp > TEMP_HIGH:
            hit("temp_trip", m == "EMERGENCY", ex)
        if soc < SOC_LOW and solar <= load:
            hit("low_trip", m == "EMERGENCY", ex)
        served = r["solar_to_house"] + r["discharging_power"] + r["unmet_load"] + r["shed_load"]
        hit("house", abs(served - load) < EPS, ex)
        hit("solar", abs(r["solar_to_house"] + r["charging_power"] + r["excess_solar"] - solar) < EPS, ex)
        hit("limits", r["charging_power"] <= MAX_CHARGE_POWER + EPS
            and r["discharging_power"] <= MAX_DISCHARGE_POWER + EPS, ex)
        if m == "LOAD_SHED":
            hit("shed_crit", r["discharging_power"] <= crit + EPS and r["shed_load"] == load - crit, ex)
        hit("no_chatter", next_state(m, solar, load, soc, temp, crit, shed) == m, ex)

    # Hysteresis: same inputs, different history -> different mode
    for soc in (16, 18, 19.9):
        hit("hyst", next_state("EMERGENCY", 0, 300, soc, 30) == "EMERGENCY"
            and next_state("DISCHARGING", 0, 300, soc, 30) == "DISCHARGING", f"SOC={soc}")
    for temp in (46, 48, 50):
        hit("hyst", next_state("EMERGENCY", 0, 300, 60, temp) == "EMERGENCY"
            and next_state("DISCHARGING", 0, 300, 60, temp) == "DISCHARGING", f"T={temp}")
    for soc in (SHED_SOC + 1, SHED_SOC + SHED_HYST - 0.1):
        hit("hyst", next_state("LOAD_SHED", 0, 300, soc, 30, 100) == "LOAD_SHED"
            and next_state("DISCHARGING", 0, 300, soc, 30, 100) == "DISCHARGING", f"SOC={soc}")

    return list(rules.values())


def reachability():
    """
    Breadth-first search over (mode, SOC band, temperature band) starting from
    the initial state (IDLE, 50 %, 30 °C), with every input combination.
    Returns (reached modes, transitions found).
    """
    start = ("IDLE", 50.0, 30)
    seen, frontier, edges = {start}, [start], set()
    soc_points = [0, 10, 14, 17, 19, 25, 35, 42, 50, 58, 62, 80, 100]
    while frontier:
        nxt = []
        for mode, soc, temp in frontier:
            for solar, load, share, t2, shed in itertools.product(
                    [0, 300, 900], [0, 300, 900], [0.4, 1.0], [30, 47, 55], SHEDS):
                r = controller_step(mode, solar, load, soc, t2, round(load * share), shed)
                m = r["mode"]
                if m != mode:
                    edges.add((mode, m))
                # abstract the new SOC to the nearest grid point so the search ends
                s2 = min(soc_points, key=lambda p: abs(p - r["battery_soc"]))
                if r["battery_soc"] != soc:     # big jumps: move one band per step
                    s2 = soc_points[max(0, min(len(soc_points) - 1,
                                               soc_points.index(min(soc_points, key=lambda p: abs(p - soc)))
                                               + (1 if r["battery_soc"] > soc else -1)))]
                state = (m, s2, t2)
                if state not in seen:
                    seen.add(state)
                    nxt.append(state)
        frontier = nxt
    modes = {s[0] for s in seen}
    return modes, edges


def check_thermostat():
    out = []
    tr = thermo_sim(600)
    temps = [s for _, _, s, _ in tr]
    out.append({"rule": "Temperature stays in [18, 22] °C",
                "description": "Without disturbance, from s(0) = 18 for 600 minutes.",
                "checked": len(temps),
                "violations": sum(not (S_LOW - EPS <= s <= S_HIGH + EPS) for s in temps), "example": ""})
    jumps = [abs(b - a) for a, b in zip(temps, temps[1:])]
    out.append({"rule": "No reset: temperature is continuous",
                "description": "Each step changes s by at most the larger rate (1 °C/min).",
                "checked": len(jumps), "violations": sum(j > max(RATE_HEAT, -RATE_COOL) + EPS for j in jumps),
                "example": ""})
    offs = [t for t, _, _, ev in tr if "b" in ev]
    periods = [b - a for a, b in zip(offs, offs[1:])]
    expected = round((S_HIGH - S_LOW) / RATE_HEAT + (S_HIGH - S_LOW) / -RATE_COOL)
    out.append({"rule": f"Period = {expected} min, heater on 1/3 of the time",
                "description": "4 min heating (18→22) + 8 min cooling (22→18).",
                "checked": len(periods), "violations": sum(p != expected for p in periods),
                "example": ", ".join(map(str, periods[:3]))})
    # Overrides at random times: the question's model vs the project's guard
    for safe in (False, True):
        rnd = random.Random(1)
        viol, n, worst = 0, 0, 0.0
        for _ in range(200):
            a_times = rnd.sample(range(300), 60)
            tr = thermo_sim(300, a_times=a_times, safe_override=safe)
            n += len(tr)
            worst = max(worst, max(s for _, _, s, _ in tr))
            viol += sum(s > S_HIGH + 1 + EPS for _, _, s, _ in tr)
        out.append({
            "rule": ("Project model: override cannot overheat" if safe
                     else "Question model: repeated override a"),
            "description": ("a is ignored when s ≥ 22, so s stays ≤ 23 °C." if safe else
                            "200 random runs with 60 heat-now commands each. Expected weakness: "
                            "each a near 22 °C adds heat, so s creeps above 22 + 1 °C."),
            "checked": n, "violations": viol, "example": f"max s = {worst:.1f} °C",
            "expected_weakness": not safe})
    return out


def check_timed():
    out = []
    rows, _ = replay([40, 100, 140, 225, 330])
    got = [w for _, w, _ in rows]
    out.append({"rule": "Traffic-light question replayed exactly",
                "description": "Arrivals 40, 100, 140, 225, 330 s give waiting times 0, 4, 0, 4, 4 s.",
                "checked": 5, "violations": sum(a != b for a, b in zip(got, [0, 4, 0, 4, 4])),
                "example": f"got {got}"})
    rnd = random.Random(2)
    bound = T_MIN_GREEN + T_CHECK
    n = viol = 0
    for _ in range(300):
        arrivals = sorted(rnd.sample(range(1, 600), 6))
        rows, _ = replay(arrivals)
        for _, w, _ in rows:
            if w is None:
                continue
            n += 1
            viol += w > T_RUN + bound
    out.append({"rule": f"Every request is served within {T_RUN + bound} s",
                "description": f"Worst case: arrive at the start of RED ({T_RUN}) + wait the minimum green "
                               f"({T_MIN_GREEN}) + yellow ({T_CHECK}). 300 random runs.",
                "checked": n, "violations": viol, "example": ""})
    # GREEN -> PENDING must not reset the clock
    st, x, _ = ta_step("GREEN", 7, request=True, dt=0)
    out.append({"rule": "GREEN → PENDING keeps the clock",
                "description": "x is not reset on GREEN → PENDING (classroom convention).",
                "checked": 1, "violations": int(not (st == "PENDING" and x == 7)), "example": ""})
    return out


def run_all():
    energy = check_energy()
    modes, edges = reachability()
    reach = [{"rule": "All 5 modes are reachable",
              "description": "Breadth-first search from (IDLE, 50 %, 30 °C) over all inputs.",
              "checked": len(STATES), "violations": len(set(STATES) - modes),
              "example": ", ".join(sorted(set(STATES) - modes))},
             {"rule": "No transition into a mode from nowhere",
              "description": "Every mode except the start is entered by at least one transition.",
              "checked": len(STATES), "violations": len({s for s in STATES if s != "IDLE"}
                                                         - {b for _, b in edges}), "example": ""}]
    return {"energy": energy, "reach": reach, "edges": sorted(edges),
            "thermal": check_thermostat(), "timed": check_timed()}

