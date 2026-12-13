"""
db.py - SQLite history (one file next to app.py: solar_history.db)

days    : one row per saved simulated day (totals)
minutes : every simulated minute of the saved days
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).with_name("solar_history.db")

MINUTE_COLS = [
    "minute", "mode", "solar_power", "house_load", "critical_load", "shed_load",
    "solar_to_house", "charging_power", "discharging_power", "unmet_load",
    "excess_solar", "battery_soc", "temperature", "energy_in", "energy_out",
    "heater_on", "appliance_on", "th_mode", "ap_state", "grid_import", "grid_export",
]
TEXT_COLS = {"mode", "th_mode", "ap_state"}


def _connect():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS days (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT, day INTEGER, saved_at TEXT, weather TEXT,
        first_minute INTEGER, last_minute INTEGER,
        load_wh REAL, solar_used_wh REAL, unmet_wh REAL, shed_wh REAL,
        covered REAL, saved REAL, min_soc REAL, max_temp REAL,
        transitions INTEGER, emergencies INTEGER, sheds INTEGER,
        soh REAL, mode_share TEXT)""")
    con.execute(f"""CREATE TABLE IF NOT EXISTS minutes (
        day_id INTEGER, {", ".join(c + (" TEXT" if c in TEXT_COLS else " REAL") for c in MINUTE_COLS)})""")
    # Older databases: add the columns that newer versions record
    have = {row[1] for row in con.execute("PRAGMA table_info(minutes)")}
    for c in MINUTE_COLS:
        if c not in have:
            con.execute(f"ALTER TABLE minutes ADD COLUMN {c} {'TEXT' if c in TEXT_COLS else 'REAL'}")
    return con


def save_day(run_id, day, df, summary, weather=""):
    """Store one simulated day. Returns the new day id."""
    with _connect() as con:
        cur = con.execute(
            """INSERT INTO days (run_id, day, saved_at, weather, first_minute, last_minute,
               load_wh, solar_used_wh, unmet_wh, shed_wh, covered, saved, min_soc, max_temp,
               transitions, emergencies, sheds, soh, mode_share)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, day, datetime.now().isoformat(timespec="seconds"), weather,
             int(df["minute"].iloc[0]), int(df["minute"].iloc[-1]),
             summary["load_wh"], summary["solar_used_wh"], summary["unmet_wh"],
             summary["shed_wh"], summary["covered"], summary["saved"],
             summary["min_soc"], summary["max_temp"], summary["transitions"],
             summary["emergencies"], summary["sheds"], summary["soh"],
             json.dumps(summary["mode_share"])))
        day_id = cur.lastrowid
        cols = [c for c in MINUTE_COLS if c in df]
        rows = df[cols].copy()
        rows.insert(0, "day_id", day_id)
        rows.to_sql("minutes", con, if_exists="append", index=False)
    return day_id


def load_days():
    if not DB_PATH.exists():
        return pd.DataFrame()
    with _connect() as con:
        return pd.read_sql_query("SELECT * FROM days ORDER BY id DESC", con)


def load_minutes(day_id):
    with _connect() as con:
        return pd.read_sql_query(
            "SELECT * FROM minutes WHERE day_id = ? ORDER BY minute", con, params=(day_id,))


def delete_all():
    if DB_PATH.exists():
        with _connect() as con:
            con.execute("DELETE FROM minutes")
            con.execute("DELETE FROM days")
