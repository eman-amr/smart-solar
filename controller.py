"""
controller.py - Hybrid Automaton for the Smart Solar System
States: CHARGING, DISCHARGING, IDLE, EMERGENCY, LOAD_SHED
"""
from energy_model import simulate_energy

# Guards (thresholds)
SOC_LOW = 15         # % -> enter EMERGENCY
SOC_RECOVER = 20     # % -> leave EMERGENCY (hysteresis)
TEMP_HIGH = 50       # C -> enter EMERGENCY
TEMP_RECOVER = 45    # C -> leave EMERGENCY (hysteresis)
SOC_FULL = 99.9      # % -> battery considered full

SHED_SOC = 40            # % -> start shedding non-critical loads
SHED_SOC_RESERVE = 60    # % -> same, when tomorrow looks cloudy (forecast reserve)
SHED_HYST = 5            # % -> stop shedding at shed_soc + SHED_HYST

STATES = ["CHARGING", "DISCHARGING", "IDLE", "EMERGENCY", "LOAD_SHED"]


def next_state(prev, solar, load, soc, temp, critical=None, shed_soc=SHED_SOC):
    """
    Guards & transitions of the hybrid automaton.

    critical : the part of the load that must never be cut (fridge, lights).
               None = no load split, so LOAD_SHED is never used.
    shed_soc : SOC below which non-critical loads are cut.
    """
    if prev == "EMERGENCY":
        # Stay in EMERGENCY until the system has really recovered
        if temp > TEMP_RECOVER or (soc < SOC_RECOVER and solar <= load):
            return "EMERGENCY"
    elif temp > TEMP_HIGH or (soc < SOC_LOW and solar <= load):
        return "EMERGENCY"

    if solar > load:
        return "CHARGING" if soc < SOC_FULL else "IDLE"
    if solar == load:
        return "IDLE"

    # Solar < load: the battery has to help
    can_shed = critical is not None and critical < load
    if can_shed:
        if prev == "LOAD_SHED" and soc < shed_soc + SHED_HYST:
            return "LOAD_SHED"
        if soc < shed_soc:
            return "LOAD_SHED"
    return "DISCHARGING"


def reason(mode, solar, load, soc, temp, shed_soc=SHED_SOC):
    if mode == "CHARGING":
        return "Solar power is higher than load. Battery is charging."
    if mode == "DISCHARGING":
        return "Solar power is lower than load. Battery covers the deficit."
    if mode == "IDLE":
        return "Battery is full or power is balanced. No charging needed."
    if mode == "LOAD_SHED":
        return (f"Battery is below {shed_soc}%. Non-critical loads are switched off "
                "to keep the essentials running longer.")
    if temp > TEMP_RECOVER:
        return "Battery temperature is too high. Battery isolated for protection."
    return "Battery charge is critically low. Discharging is blocked."


def controller_step(prev, solar, load, soc, temp, critical=None, shed_soc=SHED_SOC):
    """Decide the state, then run one minute of the energy model."""
    mode = next_state(prev, solar, load, soc, temp, critical, shed_soc)

    if mode == "EMERGENCY":
        # Protection: battery is disconnected (no charge / no discharge)
        r = {
            "solar_power": solar, "house_load": load,
            "solar_to_house": min(solar, load),
            "charging_power": 0, "discharging_power": 0,
            "unmet_load": max(0, load - solar),
            "excess_solar": max(0, solar - load),
            "battery_soc": soc, "temperature": temp,
            "energy_in": 0.0, "energy_out": 0.0, "efficiency": 0.0,
        }
        r["shed_load"] = 0
    elif mode == "LOAD_SHED":
        # Only the critical part of the load is connected
        r = dict(simulate_energy(solar, critical, soc, temp))
        r["house_load"] = load
        r["shed_load"] = load - critical
    else:
        r = dict(simulate_energy(solar, load, soc, temp))
        r["shed_load"] = 0

    r["critical_load"] = load if critical is None else critical
    r["mode"] = mode
    r["reason"] = reason(mode, solar, load, soc, temp, shed_soc)
    return r
