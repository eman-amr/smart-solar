"""
profiles.py - A 24-hour day for the "Auto day" mode and simulation.py

The simulation clock starts at 06:00, so sim minute 0 = 06:00 on day 1.
"""

import random

PV_PEAK = 1200          # W the panels give at full sun (1000 W/m2)
START_HOUR = 6          # sim minute 0 is 06:00

# (from hour, to hour, total load W, critical load W)
# critical = fridge + lights + router: never switched off by LOAD_SHED
LOAD_PROFILE = [
    (0, 6, 100, 60),     # night: fridge + router
    (6, 18, 250, 120),   # day
    (18, 24, 300, 100),  # evening: TV, fan, cooking (lights + fridge critical)
]


def clock_hour(sim_minute):
    """Hour of day (0-24, with fractions) for a simulation minute."""
    return ((START_HOUR * 60 + sim_minute) % (24 * 60)) / 60


def day_index(sim_minute):
    """0 for the first calendar day, 1 for the next, ... (days change at 00:00)."""
    return (START_HOUR * 60 + sim_minute) // (24 * 60)


def clear_sky_solar(hour):
    """Triangle-shaped sunny day: 0 at 06:00 and 18:00, PV_PEAK at noon."""
    if 6 <= hour <= 18:
        return PV_PEAK * max(0.0, 1 - abs(hour - 12) / 6)
    return 0.0


def load_at(hour):
    """(total load, critical load) in W for an hour of the day."""
    for start, end, total, critical in LOAD_PROFILE:
        if start <= hour < end:
            return total, critical
    return LOAD_PROFILE[-1][2], LOAD_PROFILE[-1][3]


def solar_at(sim_minute, radiation=None, cloud_factor=0.0):
    """
    Solar power for a simulation minute.

    radiation    : list of hourly irradiance values (W/m2) from the weather
                   forecast, index 0 = 00:00 of the first day. None = no forecast.
    cloud_factor : 0 = clear sky, 1 = fully overcast (manual weather only).
    """
    hour = clock_hour(sim_minute)
    if radiation:
        idx = day_index(sim_minute) * 24 + int(hour)
        if idx + 1 < len(radiation):
            frac = hour - int(hour)
            w_m2 = radiation[idx] * (1 - frac) + radiation[idx + 1] * frac
            return round(max(0.0, w_m2) * PV_PEAK / 1000)
    return round(clear_sky_solar(hour) * (1 - cloud_factor))


def varied_load(sim_minute, total, critical):
    """
    Day-to-day and hour-to-hour variation of the house load (repeatable:
    the same day and hour always give the same value). Makes the history
    realistic enough for the ML load forecast to learn from.
    """
    day = day_index(sim_minute)
    hour = int(clock_hour(sim_minute))
    day_factor = random.Random(day * 7919).uniform(0.85, 1.25)
    hour_factor = random.Random(day * 7919 + hour * 31 + 1).uniform(0.9, 1.1)
    new_total = round(total * day_factor * hour_factor)
    return max(new_total, critical), critical


def clear_day_solar_wh():
    """Solar energy (Wh) of one clear-sky day with the triangle profile."""
    return sum(clear_sky_solar(m / 60) for m in range(24 * 60)) / 60
