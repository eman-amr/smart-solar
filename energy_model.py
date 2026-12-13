"""
energy_model.py - Battery / power-flow model for one simulation minute
"""

BATTERY_CAPACITY = 2000       # Wh
MAX_CHARGE_POWER = 500        # W
MAX_DISCHARGE_POWER = 500     # W

CHARGE_EFFICIENCY = 0.95      # at normal temperature (10-35 C)
DISCHARGE_EFFICIENCY = 0.95

# Temperature effect on efficiency (simplified, illustrative)
EFF_TEMP_HOT = 35             # C: above this, efficiency drops
EFF_TEMP_COLD = 10            # C: below this, efficiency drops
EFF_LOSS_HOT = 0.004          # per C above EFF_TEMP_HOT
EFF_LOSS_COLD = 0.003         # per C below EFF_TEMP_COLD
EFF_MIN = 0.80


def efficiency(base, temperature):
    """Battery efficiency at a given temperature."""
    if temperature > EFF_TEMP_HOT:
        base -= EFF_LOSS_HOT * (temperature - EFF_TEMP_HOT)
    elif temperature < EFF_TEMP_COLD:
        base -= EFF_LOSS_COLD * (EFF_TEMP_COLD - temperature)
    return max(EFF_MIN, base)


def simulate_energy(solar_power, house_load, soc, temperature):

    dt = 1 / 60

    ch_eff = efficiency(CHARGE_EFFICIENCY, temperature)
    dis_eff = efficiency(DISCHARGE_EFFICIENCY, temperature)

    # Current battery energy
    battery_energy = (soc / 100) * BATTERY_CAPACITY

    # Direct solar supply
    solar_to_house = min(solar_power, house_load)

    # Solar surplus and house deficit
    solar_surplus = max(0, solar_power - house_load)
    power_deficit = max(0, house_load - solar_power)

    charging_power = 0
    discharging_power = 0
    energy_in = 0.0               # Wh actually stored in the battery
    energy_out = 0.0              # Wh actually taken out of the battery

    # Initially, all remaining demand is unmet.
    # Battery discharge will reduce this value.
    unmet_load = power_deficit

    # Charging
    if solar_surplus > 0 and battery_energy < BATTERY_CAPACITY:

        available_capacity = BATTERY_CAPACITY - battery_energy
        max_power_by_capacity = available_capacity / (dt * ch_eff)

        charging_power = min(solar_surplus, MAX_CHARGE_POWER, max_power_by_capacity)

        energy_in = charging_power * dt * ch_eff
        battery_energy += energy_in

    # Discharging
    elif power_deficit > 0 and battery_energy > 0:

        max_power_by_battery = battery_energy * dis_eff / dt

        discharging_power = min(power_deficit, MAX_DISCHARGE_POWER, max_power_by_battery)

        energy_out = discharging_power * dt / dis_eff
        battery_energy -= energy_out

        # Remaining demand after battery contribution
        unmet_load = max(0, power_deficit - discharging_power)

    # Keep battery energy within its limits
    battery_energy = max(0, min(BATTERY_CAPACITY, battery_energy))

    # Calculate new SOC
    new_soc = (battery_energy / BATTERY_CAPACITY) * 100

    # Remaining unused solar power
    excess_solar = max(0, solar_surplus - charging_power)

    return {
        "solar_power": solar_power,
        "house_load": house_load,
        "solar_to_house": solar_to_house,
        "charging_power": charging_power,
        "discharging_power": discharging_power,
        "unmet_load": unmet_load,
        "excess_solar": excess_solar,
        "battery_soc": new_soc,
        "temperature": temperature,
        "energy_in": energy_in,
        "energy_out": energy_out,
        "efficiency": ch_eff if charging_power else dis_eff,
    }
