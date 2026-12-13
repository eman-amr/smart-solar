"""
weather.py - Live solar forecast from Open-Meteo (free, no API key)

fetch_forecast() returns None when there is no internet, so the
dashboard falls back to the manual weather setting.
"""
import requests

URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = (3, 6)

CLOUDY_LIMIT = 60      # % mean daytime cloud cover -> "cloudy day"

LOCATIONS = {
    "Port Said": (31.2653, 32.3019),
    "Damietta": (31.4165, 31.8133),
    "Cairo": (30.0444, 31.2357),
    "Alexandria": (31.2001, 29.9187),
    "Aswan": (24.0889, 32.8998),
}

last_error = ""


def fetch_forecast(lat, lon, days=3):
    """
    Hourly irradiance and cloud cover, starting at 00:00 today (local time).
    Returns {"time": [...], "radiation": [...W/m2], "cloud": [...%]} or None.
    """
    global last_error
    try:
        resp = requests.get(URL, params={
            "latitude": lat, "longitude": lon,
            "hourly": "shortwave_radiation,cloud_cover",
            "forecast_days": days, "timezone": "auto",
        }, timeout=TIMEOUT)
        resp.raise_for_status()
        h = resp.json()["hourly"]
        last_error = ""
        return {
            "time": h["time"],
            "radiation": [v or 0 for v in h["shortwave_radiation"]],
            "cloud": [v or 0 for v in h["cloud_cover"]],
        }
    except (requests.RequestException, KeyError, ValueError) as e:
        last_error = str(e)[:120]
        return None


def day_summary(forecast, day):
    """Mean daytime (06-18) cloud cover and solar energy (Wh/m2) for day 0, 1, 2..."""
    hours = range(day * 24 + 6, day * 24 + 18)
    cloud = [forecast["cloud"][i] for i in hours if i < len(forecast["cloud"])]
    rad = [forecast["radiation"][i] for i in hours if i < len(forecast["radiation"])]
    if not cloud:
        return None
    mean_cloud = sum(cloud) / len(cloud)
    return {
        "cloud": mean_cloud,
        "sun_wh_m2": sum(rad),
        "cloudy": mean_cloud >= CLOUDY_LIMIT,
        "date": forecast["time"][day * 24][:10],
    }
