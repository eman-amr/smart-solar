"""
metrics.py - KPIs, money, battery health and time-to-empty

Shared by the dashboard, the daily report and simulation.py so every
place shows the same numbers.
"""
from controller import SOC_LOW
from energy_model import BATTERY_CAPACITY, DISCHARGE_EFFICIENCY, efficiency

# Battery health model (simplified, illustrative only)
SOH_LOSS_PER_CYCLE = 0.02      # % health lost per equivalent full cycle
SOH_LOSS_PER_HOT_MIN = 0.002   # % health lost per minute above HOT_TEMP
HOT_TEMP = 40                  # C


def summarize(df, tariff=0.0, sell_price=0.0):
    """
    Totals for a history DataFrame (one row per simulated minute).

    Grid (when the rows have grid_import / grid_export): everything that solar
    and the battery could not give is bought from the grid, and wasted solar
    is sold. Money saved = what the house would pay with no solar - the bill.
    """
    if df is None or df.empty:
        return {
            "minutes": 0, "load_wh": 0.0, "unmet_wh": 0.0, "shed_wh": 0.0,
            "import_wh": 0.0, "export_wh": 0.0, "bill": 0.0, "self_suff": 100.0,
            "covered": 100.0, "solar_wh": 0.0, "solar_used_wh": 0.0,
            "saved": 0.0, "cycles": 0.0, "hot_minutes": 0, "soh": 100.0,
            "min_soc": None, "max_soc": None, "max_temp": None,
            "transitions": 0, "emergencies": 0, "sheds": 0, "mode_share": {},
        }

    load_wh = df["house_load"].sum() / 60
    unmet_wh = df["unmet_load"].sum() / 60
    shed_wh = df["shed_load"].sum() / 60 if "shed_load" in df else 0.0
    import_wh = df["grid_import"].sum() / 60 if "grid_import" in df else 0.0
    export_wh = df["grid_export"].sum() / 60 if "grid_export" in df else 0.0

    not_served = unmet_wh + shed_wh - import_wh
    covered = 100 * (1 - not_served / load_wh) if load_wh else 100.0

    from_solar_or_batt = (df["solar_to_house"] + df["discharging_power"]).sum() / 60
    self_suff = 100 * from_solar_or_batt / load_wh if load_wh else 100.0
    bill = import_wh / 1000 * tariff - export_wh / 1000 * sell_price
    saved = from_solar_or_batt / 1000 * tariff + export_wh / 1000 * sell_price

    out_wh = df["energy_out"].sum() if "energy_out" in df else df["discharging_power"].sum() / 60
    cycles = out_wh / BATTERY_CAPACITY
    hot_minutes = int((df["temperature"] > HOT_TEMP).sum())

    modes = df["mode"].tolist()
    changes = [(a, b) for a, b in zip(modes, modes[1:]) if a != b]

    return {
        "minutes": len(df),
        "load_wh": load_wh,
        "unmet_wh": unmet_wh,
        "shed_wh": shed_wh,
        "import_wh": import_wh,
        "export_wh": export_wh,
        "bill": bill,
        "self_suff": self_suff,
        "covered": covered,
        "solar_wh": df["solar_power"].sum() / 60,
        "solar_used_wh": (df["solar_to_house"].sum() + df["charging_power"].sum()) / 60,
        "saved": saved,
        "cycles": cycles,
        "hot_minutes": hot_minutes,
        "soh": battery_health(cycles, hot_minutes),
        "min_soc": float(df["battery_soc"].min()),
        "max_soc": float(df["battery_soc"].max()),
        "max_temp": float(df["temperature"].max()),
        "transitions": len(changes),
        "emergencies": sum(b == "EMERGENCY" for _, b in changes) + (modes[0] == "EMERGENCY"),
        "sheds": sum(b == "LOAD_SHED" for _, b in changes) + (modes[0] == "LOAD_SHED"),
        "mode_share": (df["mode"].value_counts(normalize=True) * 100).to_dict(),
    }


def battery_health(cycles, hot_minutes):
    """State of health in %: cycling and heat both wear the battery."""
    soh = 100 - SOH_LOSS_PER_CYCLE * cycles - SOH_LOSS_PER_HOT_MIN * hot_minutes
    return max(0.0, soh)


def time_to_empty(soc, discharging_power, temperature):
    """
    Hours until the battery reaches the EMERGENCY trip level (SOC_LOW)
    at the current discharge power. None when it is not discharging.
    """
    if discharging_power <= 0 or soc <= SOC_LOW:
        return None
    usable_wh = (soc - SOC_LOW) / 100 * BATTERY_CAPACITY
    eff = efficiency(DISCHARGE_EFFICIENCY, temperature)
    return usable_wh * eff / discharging_power


def fmt_hours(hours):
    if hours is None:
        return "—"
    if hours >= 48:
        return f"{hours / 24:.1f} d"
    h, m = int(hours), int(round((hours - int(hours)) * 60))
    if m == 60:
        h, m = h + 1, 0
    return f"{h}h {m:02d}m"
