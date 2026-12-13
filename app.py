"""
app.py - Smart Solar Energy Management System (Interactive Dashboard)
Run: python -m streamlit run app.py
"""
import time
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import appliance
import bot
import db
import forecast_ml
import notifier
import thermal
import verification
import weather
from appliance import APPLIANCE_W, PROJECT_NAME, RequestLog, T_MIN_GREEN, ta_step
from controller import (
    controller_step, next_state, reason, STATES, SOC_LOW, TEMP_HIGH,
    SOC_RECOVER, TEMP_RECOVER, SHED_SOC, SHED_SOC_RESERVE, SHED_HYST
)
from energy_model import BATTERY_CAPACITY
from metrics import summarize, time_to_empty, fmt_hours
from notifier import notify
from profiles import (clock_hour, clear_day_solar_wh, day_index, load_at, solar_at,
                      varied_load, PV_PEAK)
from thermal import HEATER_W, thermostat_step
from reports import day_csv, day_pdf, summary_text

st.set_page_config(
    page_title="Smart Solar EMS",
    page_icon="☀️",
    layout="wide"
)

rerun = getattr(st, "rerun", None) or st.experimental_rerun

# ---------------- Palette ----------------

BG = "#0d1722"
PANEL = "#122131"
PANEL2 = "#162a3c"
LINE = "#22384d"
TXT = "#e2e8f0"
MUT = "#8ba0b4"
AMBER = "#f5b740"
RED = "#e5484d"
TEAL = "#3cc9a8"
BLUE = "#60a5fa"
VIOLET = "#a78bfa"
MONO = "JetBrains Mono, ui-monospace, monospace"

COLORS = {
    "CHARGING": TEAL,
    "DISCHARGING": BLUE,
    "IDLE": AMBER,
    "EMERGENCY": RED,
    "LOAD_SHED": VIOLET,
}

TH_COLORS = {"HEATING": "#fb923c", "COOLING": BLUE}
AP_COLORS = {"RED": TEAL, "GREEN": MUT, "PENDING": AMBER, "YELLOW": VIOLET}

STEP_ID = {"CHARGING": "S1", "DISCHARGING": "S2", "IDLE": "S3", "EMERGENCY": "S4", "LOAD_SHED": "S5"}


def label(state):
    return state.replace("_", " ")


PRESETS = {
    "Sunny Day": dict(solar=900, load=350, temp=30, extra_heat=0.0),
    "Cloudy Day": dict(solar=150, load=350, temp=25, extra_heat=0.0),
    "High Load": dict(solar=500, load=1100, temp=35, extra_heat=0.0),
    "Low Battery": dict(solar=50, load=400, temp=30, soc=12.0, extra_heat=0.0),
    "Heat Wave": dict(solar=700, load=400, temp=55, extra_heat=0.8),
}

THERMO = "Thermostat automaton"

SKY = {"Sunny": 0.0, "Partly cloudy": 0.45, "Cloudy": 0.8}

CURRENCY = "EGP"
DAY = 24 * 60

TG_LOG = {
    "sent": "alert sent ✅",
    "failed": "alert FAILED",
    "off": "alerts OFF → put your bot token in .streamlit/secrets.toml",
    "cooldown": "skipped (cooldown)"
}


def tg_status(status):
    """Log text for a Telegram result, with Telegram's own reason on failure."""
    msg = TG_LOG[status]
    if status == "failed" and notifier.last_error:
        msg += f" → {notifier.last_error}"
    return msg


# ---------------- Look & feel ----------------

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500;600;700&display=swap');
:root{--bg:#0d1722;--panel:#122131;--panel2:#162a3c;--line:#22384d;--txt:#e2e8f0;
      --mut:#8ba0b4;--amber:#f5b740;--red:#e5484d;--teal:#3cc9a8;--violet:#a78bfa}
html,body,.stApp,.stApp p,.stApp label,.stApp button,.stMarkdown div{font-family:'Inter',system-ui,sans-serif}
[data-testid="stIconMaterial"]{font-family:'Material Symbols Rounded'!important}
.stApp{background:var(--bg)}
header[data-testid="stHeader"]{background:transparent}
.block-container{padding-top:1.4rem;padding-bottom:2rem;max-width:1500px}
.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
.cap{font-family:'JetBrains Mono',monospace;font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:var(--mut)}

/* panels */
.panel{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:18px 20px;margin-bottom:14px}
.ph{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:12px}
.ph .cap{white-space:nowrap}
.ph .hint{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.hint{font-size:13px;color:var(--mut)}

/* top bar */
.topbar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:4px 0 14px;
        border-bottom:1px solid var(--line);margin-bottom:14px}
.logo{width:36px;height:36px;border-radius:6px;background:var(--amber);color:#1a1204;
      font:700 12px 'JetBrains Mono',monospace;display:flex;align-items:center;justify-content:center}
.brand{font:700 16px 'JetBrains Mono',monospace;letter-spacing:.14em;color:var(--txt)}
.brand-sub{font-size:13px;color:var(--mut)}
.steps{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.step{font:500 12px 'JetBrains Mono',monospace;letter-spacing:.06em;padding:5px 10px;
      border:1px solid var(--line);border-radius:4px;color:var(--mut)}
.step.on{color:#0d1722;font-weight:700;border-color:transparent}
.chev{color:var(--mut);font-size:13px}
.tright{margin-left:auto;display:flex;align-items:center;gap:12px}
.live{font:500 12px 'JetBrains Mono',monospace;letter-spacing:.06em;padding:5px 10px;border-radius:4px;border:1px solid}
.clock{font:600 17px 'JetBrains Mono',monospace;color:var(--txt)}
.clock small{font-size:12px;color:var(--mut);margin-right:6px}

/* banner */
.banner{background:var(--red);color:#fff;padding:10px 16px;border-radius:6px;font-weight:500;
        font-size:15px;display:flex;gap:10px;align-items:center;margin-bottom:14px}
.banner.shed{background:#5b4a9e}

/* battery */
.batt{display:grid;grid-template-columns:96px minmax(0,1fr);gap:14px}
.cells{position:relative;border:1px solid var(--line);border-radius:6px;padding:5px;display:flex;
       flex-direction:column;gap:4px;height:290px;width:56px;margin-left:38px}
.cell{flex:1;border-radius:3px;background:#1c3046}
.mark{position:absolute;left:-42px;right:-6px;border-top:3px solid}
.mark span{position:absolute;left:0;top:-17px;font:600 10px 'JetBrains Mono',monospace;letter-spacing:.06em}
.big{white-space:nowrap;font:700 clamp(26px,2.6vw,44px) 'JetBrains Mono',monospace;letter-spacing:-.02em;line-height:1;margin:2px 0 12px}
.kv{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-top:1px solid var(--line);font-size:14px}
.kv span,.kv b{white-space:nowrap}
.kv b{overflow:hidden;text-overflow:ellipsis;min-width:0}
.kv span{color:var(--mut)} .kv b{font:600 13px 'JetBrains Mono',monospace;color:var(--txt);text-align:right}

/* status card */
.status{border-radius:8px;padding:16px 20px;margin-bottom:14px;border:1px solid}
.status .cap{font-weight:700}
.status p{margin:10px 0 0;font-size:15px;color:var(--txt)}
.track{height:8px;background:#1c3046;border-radius:2px;margin:14px 0 10px;overflow:hidden}
.track div{height:100%}
.status .foot{font:500 13px 'JetBrains Mono',monospace;color:var(--txt)}

/* kpi strip: 12 tiles, 2 rows of 6 */
.kpis{display:grid;grid-template-columns:repeat(6,1fr);background:var(--panel);border:1px solid var(--line);
      border-radius:8px;margin-bottom:14px}
.kpi{padding:14px 18px;border-right:1px solid var(--line)}
.kpi:nth-child(6n){border-right:none}
.kpi:nth-child(-n+6){border-bottom:1px solid var(--line)}
.kpi .l{font-size:13px;color:var(--mut)} .kpi .v{font:700 20px 'JetBrains Mono',monospace;margin-top:6px;color:var(--txt)}

/* log */
.logbox{max-height:380px;overflow-y:auto}
.lrow{display:grid;grid-template-columns:70px 66px 1fr;padding:9px 4px;border-top:1px solid var(--line);
      font:13px 'JetBrains Mono',monospace;color:var(--txt)}
.lrow .t{color:var(--mut)} .lrow .k{font-weight:700}

/* charts */
[data-testid="stPlotlyChart"]{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px}

/* sidebar */
[data-testid="stSidebar"]{background:#0a131d;border-right:1px solid var(--line)}
.sbl{font:600 11px 'JetBrains Mono',monospace;letter-spacing:.16em;text-transform:uppercase;color:var(--mut);margin:20px 0 4px}
.fc{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px 12px;font-size:13px;color:var(--txt);margin:6px 0}
.fc b{font-family:'JetBrains Mono',monospace}

/* buttons */
.stButton>button,.stDownloadButton>button{border-radius:6px;border:1px solid var(--line);background:var(--panel);color:var(--txt);
                 font-size:13px;font-weight:500;min-height:36px}
.stButton>button:hover,.stButton>button:focus:not(:active){border-color:var(--amber);color:var(--amber)}
button[kind="primary"],button[data-testid="stBaseButton-primary"]{background:var(--amber)!important;
  border-color:var(--amber)!important;color:#1a1204!important}
button[kind="primary"] p,button[data-testid="stBaseButton-primary"] p{color:#1a1204!important;font-weight:600}
@media(max-width:1100px){.kpis{grid-template-columns:repeat(3,1fr)}}
</style>
""", unsafe_allow_html=True)


def html(markup, where=st):
    # Strip leading spaces: Markdown would show indented HTML lines as code
    # and drop blank lines: a blank line ends an HTML block (an empty SVG pill broke the diagram)
    markup = "\n".join(line.strip() for line in markup.split("\n") if line.strip())
    where.markdown(markup, unsafe_allow_html=True)


def fmt_clock(minute):
    m = 6 * 60 + minute
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


# ---------------- State ----------------

def reset():
    ss = st.session_state

    ss.minute, ss.soc, ss.mode = 0, 50.0, "IDLE"
    ss.history, ss.log, ss.resp_ms = [], [], []
    ss.transitions, ss.emergencies, ss.sheds = 0, 0, 0
    ss.running = False
    ss.day_start = 0                       # history index where the current day began
    ss.run_id = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Prevent repeated custom alerts
    ss.custom_soc_alert_active = False
    ss.custom_temp_alert_active = False

    # Thermal automaton (thermostat): s(0) := 18, starts HEATING
    ss.th_mode, ss.batt_temp, ss.heat_req = "HEATING", float(thermal.S_INIT), False

    # Appliance timed automaton: READY with the minimum gap already passed
    ss.ap_state, ss.ap_x, ss.ap_req = "GREEN", T_MIN_GREEN, False
    ss.ap_log, ss.ap_runs, ss.ap_blocked = RequestLog(), 0, False


if "minute" not in st.session_state or "th_mode" not in st.session_state:
    reset()

for k, v in {
    "solar": 350, "load": 200, "temp": 32, "crit_share": 45,
    "auto_day": False, "weather_src": "Live forecast", "location": "Port Said",
    "sky_today": "Sunny", "sky_tomorrow": "Sunny", "smart_reserve": True,
    "tariff": 2.0, "custom_soc_limit": 25, "custom_temp_limit": 45,
    "daily_report": True, "bot_enabled": True,
    "thermal_mode": THERMO, "extra_heat": 0.0, "load_variation": True,
    "grid": False, "sell_price": 1.0,
}.items():
    st.session_state.setdefault(k, v)


def clock():
    return fmt_clock(st.session_state.minute)


def add_log(color, text):
    ss = st.session_state
    ss.log.insert(0, (clock(), color, text))
    ss.log = ss.log[:150]


# ---------------- Weather & inputs ----------------

@st.cache_data(ttl=1800, show_spinner=False)
def get_forecast(location):
    lat, lon = weather.LOCATIONS[location]
    return weather.fetch_forecast(lat, lon)


def ctx():
    """
    Everything the controller needs for the current minute:
    inputs (manual sliders or the auto day profile) and the forecast reserve.
    """
    ss = st.session_state
    fc = get_forecast(ss.location) if ss.weather_src == "Live forecast" else None
    today_i = day_index(ss.minute)

    if ss.auto_day:
        hour = clock_hour(ss.minute)
        load, crit = load_at(hour)
        if ss.load_variation:
            load, crit = varied_load(ss.minute, load, crit)
        solar = solar_at(ss.minute, fc["radiation"] if fc else None, SKY[ss.sky_today])
    else:
        solar, load = ss.solar, ss.load
        crit = round(load * ss.crit_share / 100)

    # Composition with the other two automata
    thermo = ss.thermal_mode == THERMO
    temp = round(ss.batt_temp, 1) if thermo else ss.temp
    heater_on = thermo and ss.th_mode == "HEATING"
    appliance_on = ss.ap_state == "RED"
    if heater_on:                       # the battery heater is a critical load
        load, crit = load + HEATER_W, crit + HEATER_W
    if appliance_on:                    # the washing machine is non-critical
        load += APPLIANCE_W

    # Tomorrow: weather forecast + ML load forecast
    tomorrow = weather.day_summary(fc, today_i + 1) if fc else None
    if tomorrow:
        tomorrow_cloudy = tomorrow["cloudy"]
        sky_text = f"{tomorrow['cloud']:.0f}% cloud"
        solar_tomorrow = tomorrow["sun_wh_m2"] * PV_PEAK / 1000
    elif fc:
        tomorrow_cloudy, sky_text = False, "beyond forecast"
        solar_tomorrow = clear_day_solar_wh()
    else:
        tomorrow_cloudy = ss.sky_tomorrow == "Cloudy"
        sky_text = ss.sky_tomorrow.lower()
        solar_tomorrow = clear_day_solar_wh() * (1 - SKY[ss.sky_tomorrow])

    ml = ss.get("ml")
    load_tomorrow = ml["tomorrow_wh"] if ml else None
    short = load_tomorrow is not None and solar_tomorrow < load_tomorrow

    reserve = ss.smart_reserve and (tomorrow_cloudy or short)
    return {
        "solar": solar, "load": load, "crit": crit, "temp": temp,
        "heater_on": heater_on, "appliance_on": appliance_on,
        "shed_soc": SHED_SOC_RESERVE if reserve else SHED_SOC,
        "reserve": reserve, "tomorrow_cloudy": tomorrow_cloudy, "short": short,
        "solar_tomorrow": solar_tomorrow, "load_tomorrow": load_tomorrow,
        "sky_text": sky_text, "forecast": fc,
    }


def refresh_ml():
    """(Re)train the ML load forecast from the saved days."""
    ss = st.session_state
    try:
        days_df = db.load_days()
        days = forecast_ml.days_from_db(days_df, db.load_minutes) if not days_df.empty else []
        model = forecast_ml.train(days)
    except Exception:
        days, model = [], None
    if model:
        pred = forecast_ml.predict(model)
        ss.ml = {"model": model, "days": days, "pred": pred, "tomorrow_wh": float(pred.sum()),
                 "mae": model["mae_w"], "n_days": len(days)}
    else:
        ss.ml = None
        ss.ml_days = len(days)


def apply_preset(name):
    p = PRESETS[name]
    ss = st.session_state

    ss.auto_day = False          # presets are manual values
    ss.solar = p["solar"]
    ss.load = p["load"]
    ss.temp = p["temp"]          # used in "Manual slider" thermal mode
    ss.extra_heat = p["extra_heat"]   # used in thermostat mode (no reset of s)

    if "soc" in p:
        ss.soc = p["soc"]

    add_log("#a78bfa", f"User → Station: scenario {name}")


def test_alert():
    status = notify(
        "🧪 Test alert from Smart Solar Dashboard. Telegram is connected!",
        force=True
    )
    add_log("#a78bfa", f"Control → Telegram: test {tg_status(status)}")


# ---------------- Custom Telegram Alerts ----------------

def check_custom_alerts(battery_soc, temperature):
    ss = st.session_state

    soc_limit = ss.custom_soc_limit
    temp_limit = ss.custom_temp_limit

    # Battery alert
    if battery_soc <= soc_limit:
        if not ss.custom_soc_alert_active:
            message = (
                "🔋 CUSTOM BATTERY ALERT\n"
                f"Battery level: {battery_soc:.1f}%\n"
                f"Your alert limit: {soc_limit}%\n"
                f"Time: {clock()}"
            )
            status = notify(message, force=True)
            add_log("#ef4444", f"Battery alert → Telegram: {tg_status(status)}")
            ss.custom_soc_alert_active = True
    else:
        # Allow a new alert after recovery
        ss.custom_soc_alert_active = False

    # Temperature alert
    if temperature >= temp_limit:
        if not ss.custom_temp_alert_active:
            message = (
                "🌡️ CUSTOM TEMPERATURE ALERT\n"
                f"Battery temperature: {temperature}°C\n"
                f"Your alert limit: {temp_limit}°C\n"
                f"Time: {clock()}"
            )
            status = notify(message, force=True)
            add_log("#ef4444", f"Temperature alert → Telegram: {tg_status(status)}")
            ss.custom_temp_alert_active = True
    else:
        # Allow a new alert after temperature decreases
        ss.custom_temp_alert_active = False


# ---------------- Mode changes + Telegram messages ----------------

def report_transition(old_mode, new_mode, why, soc, c):
    """Log a mode change and send the matching Telegram message."""
    ss = st.session_state

    ss.transitions += 1
    add_log("#eab308", f"Control → Solar Station: switch {old_mode} → {new_mode}")

    if new_mode == "EMERGENCY":
        ss.emergencies += 1
        status = notify(
            "🚨 EMERGENCY: Smart Solar System\n"
            f"Time: {clock()}\n"
            f"Reason: {why}\n"
            f"Battery SOC: {soc:.1f}%\n"
            f"Temperature: {c['temp']}°C\n"
            f"Solar: {c['solar']} W | Load: {c['load']} W",
            force=True
        )
        add_log("#ef4444", f"Control → Telegram: {tg_status(status)}")

    elif old_mode == "EMERGENCY":
        status = notify(
            "✅ RECOVERED: Smart Solar System\n"
            f"Time: {clock()}\n"
            f"System is back to {label(new_mode)}\n"
            f"Battery SOC: {soc:.1f}% | Temperature: {c['temp']}°C",
            force=True
        )
        add_log("#22c55e", f"Control → Telegram: recovery {tg_status(status)}")

    if new_mode == "LOAD_SHED":
        ss.sheds += 1
        status = notify(
            "⚡ LOAD SHEDDING: Smart Solar System\n"
            f"Time: {clock()}\n"
            f"Battery {soc:.1f}% is below {c['shed_soc']}%"
            + (" (reserve for a cloudy tomorrow)" if c["reserve"] else "") + "\n"
            f"Switched OFF: {c['load'] - c['crit']} W of non-critical load\n"
            f"Still ON: {c['crit']} W critical load (fridge, lights)",
            force=True
        )
        add_log("#a78bfa", f"Control → Telegram: load shed {tg_status(status)}")

    elif old_mode == "LOAD_SHED" and new_mode != "EMERGENCY":
        status = notify(
            "🔌 LOADS RESTORED: Smart Solar System\n"
            f"Time: {clock()}\n"
            f"All loads are back on. Mode: {label(new_mode)}\n"
            f"Battery SOC: {soc:.1f}%",
            force=True
        )
        add_log("#22c55e", f"Control → Telegram: loads restored {tg_status(status)}")


def instant_emergency_check():
    """
    Enter / leave EMERGENCY immediately when a slider or preset
    changes, without waiting for Advance. Time and SOC do not move;
    other mode changes still happen on a step.
    """
    ss = st.session_state
    c = ctx()

    new_mode = next_state(ss.mode, c["solar"], c["load"], ss.soc, c["temp"], c["crit"], c["shed_soc"])

    entering = new_mode == "EMERGENCY" and ss.mode != "EMERGENCY"
    leaving = ss.mode == "EMERGENCY" and new_mode != "EMERGENCY"

    if entering or leaving:
        why = reason(new_mode, c["solar"], c["load"], ss.soc, c["temp"], c["shed_soc"])
        report_transition(ss.mode, new_mode, why, ss.soc, c)
        ss.mode = new_mode


# ---------------- Reports & history ----------------

def current_day_df():
    ss = st.session_state
    rows = ss.history[ss.day_start:]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def weather_label():
    ss = st.session_state
    if ss.weather_src == "Live forecast":
        return f"live forecast ({ss.location})"
    return f"manual (today {ss.sky_today.lower()}, tomorrow {ss.sky_tomorrow.lower()})"


def send_report_telegram(df, title):
    """Summary message + PDF + CSV to Telegram."""
    ss = st.session_state
    if df.empty:
        status = notify("📊 No data yet: advance the simulation first.", force=True)
        add_log("#60a5fa", f"Control → Telegram: report {tg_status(status)}")
        return
    status = notify(summary_text(df, ss.tariff, CURRENCY, title), force=True)
    if status == "sent":
        stamp = f"D{day_index(int(df['minute'].iloc[-1])) + 1}_{fmt_clock(int(df['minute'].iloc[-1])).replace(':', '')}"
        notifier.send_document(f"solar_report_{stamp}.pdf", day_pdf(df, ss.tariff, CURRENCY))
        notifier.send_document(f"solar_data_{stamp}.csv", day_csv(df))
    add_log("#60a5fa", f"Control → Telegram: {title.lower()} {tg_status(status)}")


def save_current_day(auto=False):
    """Save the current day to SQLite and start a new one."""
    ss = st.session_state
    df = current_day_df()
    if df.empty:
        return
    try:
        db.save_day(ss.run_id, day_index(int(df["minute"].iloc[0]) - 1) + 1, df,
                    summarize(df, ss.tariff), weather_label())
        add_log("#8ba0b4", f"System: day saved to history ({len(df)} min)")
    except Exception as e:
        add_log("#ef4444", f"System: could not save history → {str(e)[:80]}")
    if auto and ss.daily_report:
        send_report_telegram(df, "Daily report")
    ss.day_start = len(ss.history)
    refresh_ml()


# ---------------- Thermal + appliance automata ----------------

def step_thermal():
    """One minute of the thermostat (only in thermostat mode)."""
    ss = st.session_state
    if ss.thermal_mode != THERMO:
        ss.heat_req = False
        return
    before = ss.batt_temp
    ss.th_mode, ss.batt_temp, ev = thermostat_step(ss.th_mode, ss.batt_temp, a=ss.heat_req,
                                                   extra_heat=ss.extra_heat)
    if ss.heat_req and "a" not in ev:
        add_log("#fb923c", f"Thermostat: heat-now (a) ignored at {before:.1f}°C "
                           f"({'already heating' if ss.th_mode == 'HEATING' else 's ≥ 22'})")
    ss.heat_req = False
    if "b" in ev:
        add_log("#fb923c", f"Thermostat → Heater: OFF (b) at {before:.1f}°C → COOLING")
    if "a" in ev:
        add_log("#fb923c", f"Thermostat → Heater: ON by heat-now (a) at {before:.1f}°C")
    if "low" in ev:
        add_log("#fb923c", f"Thermostat → Heater: ON at {before:.1f}°C → HEATING")


def appliance_allowed():
    """Extra guard from the energy automaton: may the washing machine start now?"""
    ss = st.session_state
    if ss.mode in ("LOAD_SHED", "EMERGENCY"):
        return False
    c = ctx()
    return ss.soc >= c["shed_soc"] + SHED_HYST or c["solar"] >= c["load"] + APPLIANCE_W


def step_appliance():
    """One minute of the appliance timed automaton (traffic-light structure)."""
    ss = st.session_state
    req = ss.ap_req
    ss.ap_req = False
    allowed = appliance_allowed()
    before = ss.ap_state
    if req:
        ss.ap_log.arrive(ss.minute, before)
    ss.ap_state, ss.ap_x, ev = ta_step(ss.ap_state, ss.ap_x, request=req, allowed=allowed)

    if req and before == "RED":
        add_log("#c084fc", "Appliance: request while already RUNNING (waiting time 0)")
    if "pending" in ev:
        add_log("#c084fc", f"Appliance: request → WAIT (only {ss.ap_x - 1:.0f} of {T_MIN_GREEN} min since last run)")
    if "sigY" in ev:
        add_log("#c084fc", "Appliance: → CHECK (sigY), 4-minute pre-start check")
    if ss.ap_state == "YELLOW" and not allowed and ss.ap_x > appliance.T_CHECK:
        if not ss.ap_blocked:
            add_log("#c084fc", "Appliance: CHECK holds, battery too low / load shedding")
            ss.ap_blocked = True
    if "sigR" in ev:
        ss.ap_blocked = False
        ss.ap_runs += 1
        ss.ap_log.served(ss.minute)
        waits = [r[1] for r in ss.ap_log.rows if r[1] is not None and r[2] == "served"]
        add_log("#c084fc", f"Appliance: washing machine STARTED (sigR), waited {waits[-1] if waits else 0} min")
        status = notify(f"🧺 Washing machine started at {clock()} "
                        f"(waited {waits[-1] if waits else 0} min)", force=True)
        add_log("#60a5fa", f"Control → Telegram: appliance {tg_status(status)}")
    if "sigG" in ev:
        add_log("#c084fc", "Appliance: cycle finished (sigG) → READY")


def request_heat():
    st.session_state.heat_req = True
    add_log("#a78bfa", "User → Thermostat: heat now (a)")


def request_wash():
    st.session_state.ap_req = True
    add_log("#a78bfa", "User → Appliance: run the washing machine")


# ---------------- Simulation ----------------

def advance(n=1):
    ss = st.session_state

    for _ in range(n):
        step_thermal()
        step_appliance()
        c = ctx()

        add_log(
            "#22c55e",
            f"Solar Station → Control: PV={c['solar']}W, "
            f"Load={c['load']}W, SOC={ss.soc:.1f}%, T={c['temp']}°C"
        )

        t0 = time.perf_counter()
        r = controller_step(ss.mode, c["solar"], c["load"], ss.soc, c["temp"], c["crit"], c["shed_soc"])
        ss.resp_ms.append((time.perf_counter() - t0) * 1000)
        ss.resp_ms = ss.resp_ms[-500:]

        if r["mode"] != ss.mode:
            report_transition(ss.mode, r["mode"], r["reason"], r["battery_soc"], c)
        else:
            add_log("#3b82f6", f"Control → Solar Station: keep {r['mode']}")

        ss.mode = r["mode"]
        ss.soc = r["battery_soc"]

        # Check custom alerts on every simulation step
        check_custom_alerts(ss.soc, c["temp"])

        ss.minute += 1
        r["minute"] = ss.minute
        r["shed_soc"] = c["shed_soc"]
        r["heater_on"] = int(c["heater_on"])
        r["appliance_on"] = int(c["appliance_on"])
        r["th_mode"] = ss.th_mode if ss.thermal_mode == THERMO else "MANUAL"
        r["ap_state"] = ss.ap_state
        r["ap_x"] = ss.ap_x
        r["grid_import"] = (r["unmet_load"] + r["shed_load"]) if ss.grid else 0
        r["grid_export"] = r["excess_solar"] if ss.grid else 0
        ss.history.append(r)

        # Every 24 simulated hours: save the day + daily report
        if ss.minute % DAY == 0:
            save_current_day(auto=True)


if "ml" not in st.session_state:
    refresh_ml()

# ---------------- Telegram bot commands ----------------
# Processed at the top of a full run, before any widget exists,
# so changing slider / toggle values here is allowed.

token, chat_id = notifier.credentials()
bot_active = bool(token) and st.session_state.bot_enabled
if bot_active:
    bot.ensure_running(token, chat_id)
else:
    bot.stop()

for kind, arg in bot.pending_commands():
    if kind == "preset" and arg in PRESETS:
        apply_preset(arg)
        add_log("#a78bfa", f"Telegram bot → Control: scenario {arg}")
    elif kind == "advance":
        advance(int(arg or 10))
        add_log("#a78bfa", f"Telegram bot → Control: +{arg} min")
    elif kind == "live":
        st.session_state.running = not st.session_state.running
        add_log("#a78bfa", f"Telegram bot → Control: live {'ON' if st.session_state.running else 'OFF'}")
        notify(f"⏯ Live simulation is now {'ON' if st.session_state.running else 'paused'}.", force=True)
    elif kind == "auto":
        st.session_state.auto_day = not st.session_state.auto_day
        add_log("#a78bfa", f"Telegram bot → Control: auto day {'ON' if st.session_state.auto_day else 'OFF'}")
        notify(f"🌗 Auto day profile is now {'ON' if st.session_state.auto_day else 'OFF'}.", force=True)
    elif kind == "report":
        send_report_telegram(current_day_df(), "Report so far")
    elif kind == "heat":
        request_heat()
        add_log("#a78bfa", "Telegram bot → Thermostat: heat now (a)")
        notify("🔥 Heat-now (a) sent to the thermostat: applied on the next minute.", force=True)
    elif kind == "wash":
        request_wash()
        add_log("#a78bfa", "Telegram bot → Appliance: run the washing machine")
        notify(f"🧺 Washing-machine request received. Appliance is {PROJECT_NAME[st.session_state.ap_state]}.",
               force=True)


# ---------------- Sidebar: controls ----------------

sb = st.sidebar
ss_ = st.session_state

html(
    '<div style="display:flex;align-items:center;gap:10px;padding:2px 0 4px">'
    '<div class="logo">SS</div><div><div class="brand" style="font-size:14px">CONTROLS</div>'
    '<div class="brand-sub" style="font-size:12px">Inputs & scenarios</div></div></div>',
    sb
)

html('<p class="sbl">Inputs</p>', sb)
toggle = getattr(sb, "toggle", sb.checkbox)
toggle("Auto day profile (sun & load follow the clock)", key="auto_day",
       help="The sun rises at 06:00, peaks at noon and sets at 18:00; the house uses more in the evening.")
auto = ss_.auto_day
sb.slider("Solar power (W)", 0, 1500, step=10, key="solar", disabled=auto)
sb.slider("House load (W)", 0, 1500, step=10, key="load", disabled=auto)
sb.slider("Critical part of the load (%)", 10, 100, step=5, key="crit_share", disabled=auto,
          help="Fridge, lights, router: never switched off. The rest is cut in LOAD SHED.")
if auto:
    toggle("Realistic day-to-day load variation", key="load_variation",
           help="Each day and hour uses a bit more or less (repeatable). Gives the ML forecast something to learn.")

html('<p class="sbl">Battery temperature</p>', sb)
sb.radio("Temperature source", [THERMO, "Manual slider"], key="thermal_mode",
         label_visibility="collapsed")
if ss_.thermal_mode == THERMO:
    sb.slider("Extra heat on the battery box (°C/min)", 0.0, 1.0, step=0.1, key="extra_heat",
              help="0 = the question's model (heats +1, cools −0.5). A heat wave makes cooling too weak.")
    th1, th2 = sb.columns([1, 1])
    th1.button("🔥 Heat now (a)", on_click=request_heat, use_container_width=True)
    th2.markdown(f"<div class='hint' style='padding-top:8px'>{ss_.th_mode.lower()} · "
                 f"<b>{ss_.batt_temp:.1f}°C</b></div>", unsafe_allow_html=True)
else:
    sb.slider("Battery temperature (°C)", 0, 70, step=1, key="temp")

html('<p class="sbl">Appliances</p>', sb)
sb.button("🧺 Run the washing machine", on_click=request_wash, use_container_width=True)
sb.caption(f"Washing machine: **{PROJECT_NAME[ss_.ap_state]}** · clock x = {ss_.ap_x:.0f} min · "
           f"{appliance.APPLIANCE_W} W for {appliance.T_RUN} min, ≥ {T_MIN_GREEN} min between runs.")

html('<p class="sbl">Weather & forecast</p>', sb)
sb.radio("Weather source", ["Live forecast", "Manual"], key="weather_src", horizontal=True,
         label_visibility="collapsed")
c_now = ctx()
if ss_.weather_src == "Live forecast":
    sb.selectbox("Location", list(weather.LOCATIONS), key="location")
    fc = c_now["forecast"]
    if fc:
        today = weather.day_summary(fc, day_index(ss_.minute))
        tom = weather.day_summary(fc, day_index(ss_.minute) + 1)
        rows = ""
        for name, d in (("Today", today), ("Tomorrow", tom)):
            if d:
                icon = "☁️" if d["cloudy"] else ("⛅" if d["cloud"] >= 30 else "☀️")
                rows += (f'<div>{icon} {name} <span class="hint">{d["date"]}</span> · '
                         f'<b>{d["cloud"]:.0f}%</b> cloud · <b>{d["sun_wh_m2"] / 1000:.1f}</b> kWh/m²</div>')
        html(f'<div class="fc">{rows or "Forecast covers 3 days only."}</div>', sb)
    else:
        html('<div class="fc">⚠️ No connection to Open-Meteo. Using a clear-sky day; '
             'switch to Manual to choose the weather.</div>', sb)
else:
    sb.selectbox("Today's sky (auto day only)", list(SKY), key="sky_today")
    sb.selectbox("Tomorrow's forecast", ["Sunny", "Cloudy"], key="sky_tomorrow")
ml = ss_.get("ml")
if ml:
    mae = f" · error ±{ml['mae'] / 1000 * 24:.2f} kWh/day" if ml["mae"] is not None else ""
    ml_line = (f"🤖 ML load tomorrow: <b>{ml['tomorrow_wh'] / 1000:.2f}</b> kWh "
               f"<span class='hint'>({ml['n_days']} days learned{mae})</span>")
else:
    ml_line = (f"🤖 ML load forecast: needs 2 saved days "
               f"<span class='hint'>(have {ss_.get('ml_days', 0)})</span>")
html(f'<div class="fc">☀️ Solar tomorrow ≈ <b>{c_now["solar_tomorrow"] / 1000:.2f}</b> kWh<br>{ml_line}</div>', sb)
toggle("Smart reserve: shed earlier before a cloudy / short day", key="smart_reserve")
why = ("tomorrow looks cloudy" if c_now["tomorrow_cloudy"] else "ML: tomorrow's load > tomorrow's solar")
sb.caption(f"Load shedding starts below **{c_now['shed_soc']}%** SOC"
           + (f" (reserve ON: {why})." if c_now["reserve"] else "."))

html('<p class="sbl">Scenarios</p>', sb)
pc = sb.columns(2)
for i, name in enumerate(PRESETS):
    pc[i % 2].button(name, on_click=apply_preset, args=(name,), use_container_width=True)
sb.caption("Heat Wave: 55 °C on the manual slider, or +0.8 °C/min outside heat on the thermostat.")

html('<p class="sbl">Simulation</p>', sb)
sc = sb.columns(2)
sc[0].button("▶ 1 min", on_click=advance, type="primary", use_container_width=True)
sc[1].button("⏩ 10 min", on_click=advance, args=(10,), use_container_width=True)
sc2 = sb.columns(2)
sc2[0].button("⏩ 1 hour", on_click=advance, args=(60,), use_container_width=True)
sc2[1].button("⏭ 24 hours", on_click=advance, args=(DAY,), use_container_width=True)
toggle("Live simulation (1 min / s)", key="running")
sb.button("Reset simulation", on_click=reset, use_container_width=True)

html('<p class="sbl">Money</p>', sb)
sb.number_input(f"Electricity price ({CURRENCY}/kWh)", 0.0, 20.0, step=0.1, key="tariff",
                help="Put your real tariff here. Savings = energy the house got from solar + battery × price.")
toggle("Grid connected (buy deficit, sell surplus)", key="grid",
       help="Off = off-grid: what solar and the battery can't give is unmet / shed. "
            "On = the grid covers it and you pay for it; wasted solar is sold.")
if ss_.grid:
    sb.number_input(f"Selling price ({CURRENCY}/kWh)", 0.0, 20.0, step=0.1, key="sell_price",
                    help="Price you get for each kWh you send to the grid. Put the real value.")

html('<p class="sbl">Telegram</p>', sb)
sb.slider("Alert if battery at/below (%)", 5, 80, step=1, key="custom_soc_limit")
sb.slider("Alert if temperature at/above (°C)", 25, 70, step=1, key="custom_temp_limit")
sb.caption("Custom and EMERGENCY alerts fire instantly when a value changes, "
           "and are also checked on every simulation step.")
toggle("Daily report to Telegram (every 24 h)", key="daily_report")
toggle("Bot commands (/status, buttons…)", key="bot_enabled")
if not token:
    sb.caption("Bot is off: no token in `.streamlit/secrets.toml`.")
elif bot_active:
    sb.caption("🤖 Bot is listening: send **/menu** to your bot.")
sb.button("Send test Telegram alert", on_click=test_alert, use_container_width=True)


# ---------------- Dashboard ----------------

def dashboard():
    """Everything in the live tab. Re-drawn as one unit, so nothing is ever shown twice."""
    ss = st.session_state

    # A Telegram command is waiting: do a full run so it is applied before the widgets
    if bot.has_pending():
        rerun()

    # Live simulation: one minute per refresh
    if ss.running:
        advance()

    # Check custom alerts on every rerun too, so moving a slider or
    # picking a preset alerts immediately (not only after Advance / Live).
    if not ss.running:
        instant_emergency_check()
        check_custom_alerts(ss.soc, ctx()["temp"])

    c = ctx()
    cur = (
        ss.history[-1]
        if ss.history and ss.history[-1]["mode"] == ss.mode
        and ss.history[-1]["house_load"] == c["load"] and ss.history[-1]["solar_power"] == c["solar"]
        else controller_step(ss.mode, c["solar"], c["load"], ss.soc, c["temp"], c["crit"], c["shed_soc"])
    )

    mode = cur["mode"]
    mcol = COLORS[mode]
    df_all = pd.DataFrame(ss.history)
    df = df_all.tail(DAY)                       # charts show the last 24 h
    shed_soc = c["shed_soc"]

    # ---------------- Top bar ----------------

    steps = ""
    for i, s in enumerate(STATES):
        on = s == mode
        style = f' style="background:{COLORS[s]}"' if on else ""
        steps += f'<span class="step{" on" if on else ""}"{style}>{STEP_ID[s]} {label(s)}</span>'
        if i < len(STATES) - 1:
            steps += '<span class="chev">›</span>'

    if ss.running:
        live = f'<span class="live" style="color:{TEAL};border-color:{TEAL}">LIVE SIM · 1 min/s</span>'
    else:
        live = f'<span class="live" style="color:{MUT};border-color:{LINE}">PAUSED</span>'
    if ss.auto_day:
        live = f'<span class="live" style="color:{AMBER};border-color:{AMBER}">AUTO DAY</span>' + live
    if c["reserve"]:
        live = f'<span class="live" style="color:{VIOLET};border-color:{VIOLET}">☁ RESERVE {shed_soc}%</span>' + live
    if ss.grid:
        live = f'<span class="live" style="color:{BLUE};border-color:{BLUE}">GRID</span>' + live

    day = day_index(ss.minute) + 1

    html(f"""
    <div class="topbar">
      <div class="logo">SS</div>
      <div><span class="brand">SMART SOLAR/EMS</span>
           <span class="brand-sub">&nbsp; Hybrid controller</span></div>
      <div class="steps">{steps}</div>
      <div class="tright">{live}<span class="clock"><small>D{day}</small>{clock()}</span></div>
    </div>
    """)

    if mode == "EMERGENCY":
        html(f'<div class="banner">⚠ Emergency mode: {cur["reason"]} · '
             f'SOC {cur["battery_soc"]:.1f}% · T {cur["temperature"]}°C</div>')
    elif mode == "LOAD_SHED":
        html(f'<div class="banner shed">⚡ Load shedding: {cur["shed_load"]:.0f} W of non-critical '
             f'load is off · {cur["critical_load"]:.0f} W critical load still on</div>')

    # ---------------- Row 1: single-line diagram + battery ----------------

    to_house = cur["solar_to_house"] + cur["discharging_power"]
    soc = cur["battery_soc"]
    soc_col = RED if soc < SOC_LOW else (AMBER if soc < SOC_RECOVER + 10 else TEAL)

    def fit(text, max_w, size, ls=0.0, k=0.6):
        """Largest font size (<= size) that keeps text inside max_w pixels."""
        n = max(1, len(text))
        need = n * (size * k + ls)
        return size if need <= max_w else max(10, (max_w / n - ls) / k)

    def node(x, y, w, h, accent, title, value, sub, dim=False):
        op = 0.45 if dim else 1
        room = w - 40                       # 24 px left padding + 16 px right
        t_size = fit(title, room, 17, ls=2)
        v_size = fit(value, room, 36)
        s_size = fit(sub, room, 17, k=0.56)
        return f"""
    <g opacity="{op}">
      <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{PANEL2}" stroke="{accent}" stroke-width="2"/>
      <rect x="{x}" y="{y + 2}" width="5" height="{h - 4}" fill="{accent}"/>
      <text x="{x + 24}" y="{y + 38}" fill="{MUT}" font-family="{MONO}" font-size="{t_size:.1f}" letter-spacing="2">{title}</text>
      <text x="{x + 24}" y="{y + 84}" fill="{TXT}" font-family="{MONO}" font-size="{v_size:.1f}" font-weight="700">{value}</text>
      <text x="{x + 24}" y="{y + 120}" fill="{MUT}" font-family="Inter, sans-serif" font-size="{s_size:.1f}">{sub}</text>
    </g>"""

    def wire(points, color, dashed=False):
        pts = " ".join(f"{a},{b}" for a, b in points)
        dash = ' stroke-dasharray="6 6"' if dashed else ""
        return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3"{dash}/>'

    def pill(cx, cy, text, color):
        """Small label sitting on a wire, with its own background."""
        if not text:
            return ""
        w = len(text) * 0.6 * 15 + 20
        return (f'<rect x="{cx - w / 2:.1f}" y="{cy - 12}" width="{w:.1f}" height="24" rx="12" '
                f'fill="{PANEL}" stroke="{color}" stroke-width="1.5"/>'
                f'<text x="{cx}" y="{cy + 5}" fill="{color}" font-family="{MONO}" font-size="15" '
                f'font-weight="600" text-anchor="middle">{text}</text>')

    pv_c = AMBER if cur["solar_power"] > 0 else LINE
    house_c = TEAL if to_house > 0 else LINE
    if cur["charging_power"] > 0:
        batt_c, batt_lbl = TEAL, f"▼ {cur['charging_power']:.0f} W"
    elif cur["discharging_power"] > 0:
        batt_c, batt_lbl = BLUE, f"▲ {cur['discharging_power']:.0f} W"
    else:
        batt_c, batt_lbl = LINE, ""

    grid_w = (cur["unmet_load"] + cur["shed_load"]) if ss.grid else 0
    if ss.grid and grid_w > 0:
        load_c, load_sub = BLUE, f"grid +{grid_w:.0f} W"
    elif ss.grid and cur["excess_solar"] > 0:
        load_c, load_sub = TEAL, f"selling {cur['excess_solar']:.0f} W"
    elif cur["shed_load"] > 0:
        load_c = VIOLET
        load_sub = f"shed {cur['shed_load']:.0f} W · on {cur['critical_load']:.0f} W"
    elif cur["unmet_load"] > 0:
        load_c, load_sub = RED, f"unmet {cur['unmet_load']:.0f} W"
    else:
        load_c, load_sub = TEAL, f"{to_house:.0f} W supplied"
    net = cur["solar_power"] - cur["house_load"]

    svg = f"""
    <svg viewBox="0 0 1000 560" width="100%" xmlns="http://www.w3.org/2000/svg">
      {wire([(280, 112), (327, 112), (327, 285), (375, 285)], pv_c)}
      {wire([(625, 285), (673, 285), (673, 112), (720, 112)], house_c)}
      {wire([(460, 365), (460, 467), (280, 467)], batt_c)}
      {wire([(540, 365), (540, 467), (720, 467)], MUT, dashed=True)}
      {node(30, 40, 250, 145, AMBER, "PV ARRAY", f"{cur['solar_power']:.0f} W",
            "auto day profile" if ss.auto_day else "sunlight input", dim=cur['solar_power'] == 0)}
      {node(720, 40, 250, 145, load_c, "HOUSE LOAD", f"{cur['house_load']:.0f} W", load_sub)}
      {node(375, 205, 250, 160, mcol, "CONTROLLER", f"{STEP_ID[mode]} · {label(mode)}",
            f"ΔP {net:+.0f} W · {'live' if ss.running else 'paused'}")}
      {node(30, 395, 250, 145, soc_col, "BATTERY", f"{soc:.1f} %",
            f"{soc / 100 * BATTERY_CAPACITY / 1000:.2f} kWh stored")}
      {node(720, 395, 250, 145, BLUE, "CONTROL STATION", "TELEGRAM",
            f"{ss.emergencies} emerg. · {ss.sheds} shed · bot {'on' if bot.is_running() else 'off'}")}
      {pill(327, 198, f"{cur['solar_power']:.0f} W", pv_c)}
      {pill(673, 198, f"{to_house:.0f} W", house_c)}
      {pill(370, 467, batt_lbl, batt_c)}
      {pill(630, 467, "data / alerts", MUT)}
    </svg>"""

    r1a, r1b = st.columns([1.4, 1])

    with r1a:
        html(f'<div class="panel"><div class="ph"><span class="cap">Single-line diagram</span>'
             f'<span class="hint">real-time · values in W</span></div>{svg}</div>')

    with r1b:
        filled = round(soc / 10)
        cells = "".join(
            f'<div class="cell" style="background:{soc_col if 10 - i <= filled else "#1c3046"}"></div>'
            for i in range(10)
        )
        marks = (
            f'<div class="mark" style="bottom:{shed_soc}%;border-color:{VIOLET}">'
            f'<span style="color:{VIOLET};top:-17px">SHED</span></div>'
            f'<div class="mark" style="bottom:{SOC_RECOVER}%;border-color:{AMBER}">'
            f'<span style="color:{AMBER};top:-17px">RECOV</span></div>'
            f'<div class="mark" style="bottom:{SOC_LOW}%;border-color:{RED}">'
            f'<span style="color:{RED};top:4px">TRIP</span></div>'
        )

        if mode == "EMERGENCY":
            outlook = "isolated"
        elif mode == "LOAD_SHED":
            outlook = "essentials only"
        elif cur["charging_power"] > 0:
            outlook = "charge"
        elif cur["discharging_power"] > 0:
            outlook = "discharge"
        else:
            outlook = "hold"

        power_kw = (cur["charging_power"] - cur["discharging_power"]) / 1000
        tte = fmt_hours(time_to_empty(soc, cur["discharging_power"], cur["temperature"]))
        health = summarize(df_all)

        html(f"""
    <div class="panel">
      <div class="ph"><span class="cap">Battery · {BATTERY_CAPACITY / 1000:.0f} kWh</span>
           <span class="hint">{STEP_ID[mode]} {label(mode)}</span></div>
      <div class="batt">
        <div class="cells">{marks}{cells}</div>
        <div>
          <div class="big" style="color:{soc_col}">{soc:.1f}%</div>
          <div class="kv"><span>Power</span><b>{power_kw:+.2f} kW</b></div>
          <div class="kv"><span>Stored</span><b>{soc / 100 * BATTERY_CAPACITY / 1000:.2f} kWh</b></div>
          <div class="kv"><span>Temp</span><b>{cur['temperature']} °C</b></div>
          <div class="kv"><span>Outlook</span><b>{outlook}</b></div>
          <div class="kv"><span>Empty in</span><b>{tte}</b></div>
          <div class="kv"><span>Health</span><b>{health['soh']:.2f}% · {health['cycles']:.2f} cyc</b></div>
          <div class="kv"><span>Guards</span><b>{SOC_LOW}→{SOC_RECOVER} · shed {shed_soc}%</b></div>
        </div>
      </div>
    </div>""")

        if mode == "EMERGENCY":
            if cur["temperature"] > TEMP_RECOVER:
                pct = max(0, min(100, 100 * (70 - cur["temperature"]) / (70 - TEMP_RECOVER)))
                foot = f"T {cur['temperature']}°C · recovers at ≤ {TEMP_RECOVER}°C"
            else:
                pct = max(0, min(100, 100 * soc / SOC_RECOVER))
                foot = f"{max(0, SOC_RECOVER - soc):.1f}% to recovery · awaiting charge source"
            html(f"""
    <div class="status" style="background:rgba(229,72,77,.12);border-color:{RED}">
      <span class="cap" style="color:{RED}">⛨ Emergency active · S4</span>
      <p>{cur['reason']}</p>
      <div class="track"><div style="width:{pct:.0f}%;background:{RED}"></div></div>
      <div class="foot">{foot}</div>
    </div>""")
        elif mode == "LOAD_SHED":
            back = shed_soc + SHED_HYST
            pct = max(0, min(100, 100 * soc / back))
            html(f"""
    <div class="status" style="background:rgba(167,139,250,.12);border-color:{VIOLET}">
      <span class="cap" style="color:{VIOLET}">⚡ Load shedding · S5</span>
      <p>{cur['reason']}</p>
      <div class="track"><div style="width:{pct:.0f}%;background:{VIOLET}"></div></div>
      <div class="foot">loads back at ≥ {back}% SOC or when solar covers the full load</div>
    </div>""")
        else:
            extra = (f" Tomorrow looks cloudy ({c['sky_text']}), so shedding starts early at {shed_soc}%."
                     if c["reserve"] else "")
            html(f"""
    <div class="status" style="background:{mcol}12;border-color:{mcol}66">
      <span class="cap" style="color:{mcol}">● Normal operation · {STEP_ID[mode]}</span>
      <p>{cur['reason']}{extra}</p>
    </div>""")

    # ---------------- Row 2: trend + mode share ----------------

    def base_layout(fig, title, height=330):
        fig.update_layout(
            template="plotly_dark",
            height=height,
            margin=dict(l=10, r=44, t=50, b=40),
            paper_bgcolor=PANEL,
            plot_bgcolor=PANEL,
            font=dict(family=MONO, color=MUT, size=12),
            title=dict(text=title, font=dict(family=MONO, size=12, color=MUT), x=0.01),
            legend=dict(orientation="h", y=-0.12, x=0, xanchor="left", yanchor="top",
                        font=dict(family="Inter, sans-serif", color=TXT)),
            xaxis=dict(gridcolor="rgba(255,255,255,.05)", zeroline=False),
            yaxis=dict(gridcolor="rgba(255,255,255,.06)", zeroline=False),
        )
        return fig

    r2a, r2b = st.columns([1.6, 1])

    if df.empty:
        with r2a:
            html('<div class="panel"><span class="cap">Trend · PV / Load / SOC · state bands</span>'
                 '<p class="hint" style="margin-top:12px">Press ▶ 1 min or turn on Live simulation '
                 'to start drawing the charts. Tip: turn on Auto day and press ⏭ 24 hours.</p></div>')
    else:
        ft = go.Figure()

        # State bands behind the lines
        start = 0
        modes = df["mode"].tolist()
        mins = df["minute"].tolist()
        for i in range(1, len(modes) + 1):
            if i == len(modes) or modes[i] != modes[start]:
                ft.add_vrect(x0=mins[start] - 1, x1=mins[i - 1], fillcolor=COLORS[modes[start]],
                             opacity=0.10, line_width=0, layer="below")
                start = i

        ft.add_scatter(x=df["minute"], y=df["solar_power"], name="PV W",
                       line=dict(color=AMBER, width=2))
        ft.add_scatter(x=df["minute"], y=df["house_load"], name="Load W",
                       line=dict(color="#cbd5e1", width=2))
        if df["shed_load"].sum() > 0:
            ft.add_scatter(x=df["minute"], y=df["house_load"] - df["shed_load"], name="Served W",
                           line=dict(color=VIOLET, width=1.5, dash="dot"))
        ft.add_scatter(x=df["minute"], y=df["battery_soc"], name="SOC %", yaxis="y2",
                       line=dict(color=TEAL, width=2.5))

        for lvl, col in ((shed_soc, VIOLET), (SOC_RECOVER, AMBER), (SOC_LOW, RED)):
            ft.add_shape(type="line", xref="paper", x0=0, x1=1, yref="y2", y0=lvl, y1=lvl,
                         line=dict(color=col, width=1, dash="dash"))

        n = len(df)
        every = max(1, n // 6)
        ticks = df["minute"].tolist()[::every]

        base_layout(ft, "TREND · PV / LOAD / SOC · STATE BANDS")
        ft.update_layout(
            yaxis2=dict(overlaying="y", side="right", range=[0, 100], ticksuffix="%",
                        tickvals=[0, 25, 50, 75, 100], tickmode="array",
                        showgrid=False, zeroline=False),
            xaxis=dict(tickvals=ticks, ticktext=[fmt_clock(m) for m in ticks]),
        )
        r2a.plotly_chart(ft, use_container_width=True)

        pct = (df_all["mode"].value_counts(normalize=True).reindex(STATES, fill_value=0) * 100)
        fm = go.Figure(go.Bar(
            x=pct.values, y=[f"{STEP_ID[s]} {label(s)}" for s in STATES], orientation="h",
            marker_color=[COLORS[s] for s in STATES],
            text=[f"{v:.0f}%" for v in pct.values], textposition="outside",
            textfont=dict(family=MONO, color=TXT)
        ))
        base_layout(fm, "TIME IN EACH MODE")
        fm.update_layout(xaxis=dict(range=[0, 115], ticksuffix="%"),
                         yaxis=dict(autorange="reversed", gridcolor="rgba(0,0,0,0)"),
                         showlegend=False)
        r2b.plotly_chart(fm, use_container_width=True)

    # ---------------- Row 3: KPI strip ----------------

    s = summarize(df_all, ss.tariff, ss.sell_price)

    if s["covered"] >= 95 and ss.emergencies == 0:
        perf, pcol = "Excellent", TEAL
    elif s["covered"] >= 80:
        perf, pcol = "Good", AMBER
    else:
        perf, pcol = "Needs work", RED

    if ss.grid:
        k3 = ("Grid import", f"{s['import_wh'] / 1000:.2f} kWh", BLUE if s["import_wh"] > 0 else TXT)
        k4 = ("Grid export", f"{s['export_wh'] / 1000:.2f} kWh", TEAL if s["export_wh"] > 0 else TXT)
        k8 = ("Electricity bill", f"{s['bill']:.2f} {CURRENCY}", TXT)
    else:
        k3 = ("Unmet energy", f"{s['unmet_wh']:.1f} Wh", RED if s["unmet_wh"] > 0 else TXT)
        k4 = ("Shed energy", f"{s['shed_wh']:.1f} Wh", VIOLET if s["shed_wh"] > 0 else TXT)
        k8 = ("Battery cycles", f"{s['cycles']:.2f}", TXT)
    kpis = [
        ("Load covered" if not ss.grid else "Self-sufficiency",
         f"{s['covered'] if not ss.grid else s['self_suff']:.1f}%", TXT),
        ("Solar used", f"{s['solar_used_wh'] / 1000:.2f} kWh", TXT),
        k3, k4,
        ("Money saved", f"{s['saved']:.2f} {CURRENCY}", TEAL if s["saved"] > 0 else TXT),
        ("Battery empty in", tte, AMBER if tte != "—" else TXT),
        ("Battery health", f"{s['soh']:.2f}%", TXT),
        k8,
        ("Transitions", f"{ss.transitions}", TXT),
        ("Emergencies", f"{ss.emergencies}", RED if ss.emergencies else TXT),
        ("Load-shed events", f"{ss.sheds}", VIOLET if ss.sheds else TXT),
        ("Performance", perf, pcol),
    ]
    html('<div class="kpis">' + "".join(
        f'<div class="kpi"><div class="l">{l}</div><div class="v" style="color:{col}">{v}</div></div>'
        for l, v, col in kpis
    ) + "</div>")

    # ---------------- Row 4: automaton + communication log ----------------

    r4a, r4b = st.columns([1, 1.4])

    with r4a:
        pos = {
            "CHARGING": (0.5, 0.88),
            "IDLE": (0.1, 0.6),
            "DISCHARGING": (0.9, 0.6),
            "EMERGENCY": (0.1, 0.12),
            "LOAD_SHED": (0.9, 0.12),
        }
        sub = {
            "CHARGING": "Es > L",
            "DISCHARGING": "Es < L",
            "IDLE": "full / Es = L",
            "EMERGENCY": f"SOC<{SOC_LOW} | T>{TEMP_HIGH}",
            "LOAD_SHED": f"SOC<{shed_soc} & Es<L",
        }
        # (from, to, guard label, label position along the arrow)
        edges = [
            ("IDLE", "CHARGING", "Es>L", 0.5),
            ("CHARGING", "IDLE", "SOC=100%", 0.5),
            ("CHARGING", "DISCHARGING", "Es<L", 0.5),
            ("DISCHARGING", "CHARGING", "Es>L", 0.5),
            ("IDLE", "DISCHARGING", "Es<L", 0.5),
            ("DISCHARGING", "LOAD_SHED", f"SOC<{shed_soc}", 0.5),
            ("LOAD_SHED", "DISCHARGING", f"SOC≥{shed_soc + SHED_HYST}", 0.5),
            ("LOAD_SHED", "EMERGENCY", f"SOC<{SOC_LOW} | T>{TEMP_HIGH}", 0.5),
            ("EMERGENCY", "LOAD_SHED", f"SOC≥{SOC_RECOVER} & T≤{TEMP_RECOVER}", 0.5),
            ("IDLE", "EMERGENCY", f"T>{TEMP_HIGH}", 0.5),
            ("EMERGENCY", "CHARGING", f"T≤{TEMP_RECOVER} & Es>L", 0.45, -1),
            ("LOAD_SHED", "CHARGING", "Es>L", 0.52),
        ]

        fa = go.Figure()
        for a, b, lab, t, *side in edges:
            sgn = side[0] if side else 1
            (x0, y0), (x1, y1) = pos[a], pos[b]
            dx, dy = x1 - x0, y1 - y0
            length = (dx * dx + dy * dy) ** 0.5
            ox, oy = -dy / length * 0.03, dx / length * 0.03
            hot = mode in (a, b)
            fa.add_annotation(
                x=x1 + ox, y=y1 + oy, ax=x0 + ox, ay=y0 + oy,
                xref="x", yref="y", axref="x", ayref="y", text="", showarrow=True,
                arrowhead=3, arrowsize=1.1, arrowwidth=1.5,
                arrowcolor="#5b7896" if hot else "#3d5670",
                standoff=34, startstandoff=34
            )
            fa.add_annotation(
                x=x0 + dx * t + ox * 2.5 * sgn, y=y0 + dy * t + oy * 2.5 * sgn, text=lab, showarrow=False,
                font=dict(size=10, color=MUT, family=MONO), bgcolor=PANEL
            )

        for s_, (x, y) in pos.items():
            active = s_ == mode
            fa.add_annotation(
                x=x, y=y, showarrow=False,
                text=f"<b>{STEP_ID[s_]} {label(s_)}</b><br><span style='font-size:10px'>{sub[s_]}</span>",
                font=dict(color="#0d1722" if active else TXT, size=12, family=MONO),
                bgcolor=COLORS[s_] if active else PANEL2,
                bordercolor=COLORS[s_], borderwidth=2 if active else 1, borderpad=8
            )

        base_layout(fa, "HYBRID AUTOMATON · STATES & GUARDS", height=470)
        fa.update_layout(showlegend=False,
                         margin=dict(l=10, r=10, t=50, b=30),
                         xaxis=dict(visible=False, range=[-0.08, 1.08]),
                         yaxis=dict(visible=False, range=[-0.02, 1]))
        fa.add_annotation(x=0.5, y=-0.01, showarrow=False, yanchor="top",
                          text="T>50 → S4 from any state · full transition table in Verification · Es = solar, L = load",
                          font=dict(size=10, color=MUT, family=MONO))
        st.plotly_chart(fa, use_container_width=True)

    TAG_COL = {"SIM": TEAL, "CTRL": AMBER, "TG": BLUE, "ALRT": RED, "USER": VIOLET,
               "BOT": "#f472b6", "THRM": "#fb923c", "APPL": "#c084fc", "SYS": MUT}

    def log_tag(text):
        if text.startswith(("Battery alert", "Temperature alert")):
            return "ALRT"
        if text.startswith("Telegram bot"):
            return "BOT"
        if text.startswith("Thermostat"):
            return "THRM"
        if text.startswith("Appliance"):
            return "APPL"
        if "Telegram" in text:
            return "TG"
        if text.startswith("Control → Solar Station"):
            return "CTRL"
        if text.startswith("Solar Station"):
            return "SIM"
        if text.startswith("User"):
            return "USER"
        return "SYS"

    with r4b:
        html('<div class="cap" style="padding-top:8px">Communication log</div>')
        lh2 = st
        options = ["ALL", "SIM", "CTRL", "THRM", "APPL", "TG", "ALRT", "BOT", "USER"]
        pills = getattr(st, "pills", None)
        if pills:
            chosen = lh2.pills("Filter", options, default="ALL", key="log_filter",
                               label_visibility="collapsed")
        else:
            chosen = lh2.radio("Filter", options, horizontal=True, key="log_filter",
                               label_visibility="collapsed")
        chosen = chosen or "ALL"

        rows = ""
        for t, _, m in ss.log:
            tag = log_tag(m)
            if chosen != "ALL" and tag != chosen:
                continue
            msg = m.split(": ", 1)[-1] if tag == "SIM" else m
            rows += (f'<div class="lrow"><span class="t">{t}</span>'
                     f'<span class="k" style="color:{TAG_COL[tag]}">{tag}</span><span>{msg}</span></div>')

        html(f'<div class="panel"><div class="logbox">'
             f'{rows or "<div class=lrow><span></span><span></span><span class=t>No messages yet.</span></div>"}'
             f'</div></div>')

    # ---------------- Row 5: thermal + appliance automata ----------------

    r5a, r5b = st.columns([1, 1])

    with r5a:
        thermo = ss.thermal_mode == THERMO
        th_col = TH_COLORS.get(ss.th_mode, MUT) if thermo else MUT
        state_txt = (f"{ss.th_mode} · heater {'ON' if c['heater_on'] else 'OFF'} ({HEATER_W} W)"
                     if thermo else "manual slider (thermostat off)")
        html(f"""
    <div class="panel"><div class="ph"><span class="cap">Battery thermostat · hybrid, no reset</span>
      <span class="hint">s(0) = 18 °C · +1 / −0.5 °C per min</span></div>
      <div class="kv" style="border-top:none"><span>Mode</span><b style="color:{th_col}">{state_txt}</b></div>
      <div class="kv"><span>Battery temperature s</span><b>{c['temp']:.1f} °C</b></div>
      <div class="kv"><span>Guards</span><b>s ≥ 22 / b  ·  a ∨ s ≤ 18</b></div>
      <div class="kv"><span>Outside heat</span><b>{ss.extra_heat if thermo else 0:+.1f} °C/min</b></div>
    </div>""")
        if not df.empty and "th_mode" in df:
            tail = df.tail(180)
            ftp = go.Figure()
            segments(ftp, tail["minute"].tolist(), tail["temperature"].tolist(),
                     tail["th_mode"].fillna("MANUAL").tolist()[1:],
                     {**TH_COLORS, "MANUAL": MUT}, {"HEATING": "heating", "COOLING": "cooling",
                                                    "MANUAL": "manual slider"})
            for lvl in (thermal.S_LOW, thermal.S_HIGH):
                ftp.add_shape(type="line", xref="paper", x0=0, x1=1, y0=lvl, y1=lvl,
                              line=dict(color=MUT, width=1, dash="dot"))
            ticks = tail["minute"].tolist()[::max(1, len(tail) // 5)]
            base_layout(ftp, "BATTERY TEMPERATURE · LAST 3 H", height=260)
            ftp.update_layout(xaxis=dict(tickvals=ticks, ticktext=[fmt_clock(m) for m in ticks]),
                              yaxis=dict(ticksuffix="°"))
            st.plotly_chart(ftp, use_container_width=True)

    with r5b:
        ap_col = AP_COLORS[ss.ap_state]
        html(f"""
    <div class="panel"><div class="ph"><span class="cap">Washing machine · timed automaton</span>
      <span class="hint">traffic-light structure · x = clock (min)</span></div>
      <div class="kv" style="border-top:none"><span>State</span>
        <b style="color:{ap_col}">{PROJECT_NAME[ss.ap_state]} ({ss.ap_state.lower()})</b></div>
      <div class="kv"><span>Clock x</span><b>{ss.ap_x:.0f} min</b></div>
      <div class="kv"><span>Runs</span><b>{ss.ap_runs} · {APPLIANCE_W} W · {appliance.T_RUN} min each</b></div>
      <div class="kv"><span>Battery allows a start</span><b>{'yes' if appliance_allowed() else 'no (hold in CHECK)'}</b></div>
    </div>""")
        rows = ss.ap_log.rows[-8:][::-1]
        if rows:
            body = "".join(
                f'<div class="lrow" style="grid-template-columns:90px 120px 1fr"><span class="t">{fmt_clock(a)}</span>'
                f'<span>{"…" if w is None else f"{w} min"}</span><span class="t">{note}</span></div>'
                for a, w, note in rows)
            html(f'<div class="panel"><div class="ph"><span class="cap">Requests · waiting time</span>'
                 f'<span class="hint">until the machine starts (next RED)</span></div>{body}</div>')
        else:
            html('<div class="panel"><span class="cap">Requests · waiting time</span>'
                 '<p class="hint" style="margin-top:10px">Press 🧺 Run the washing machine '
                 '(or /wash in Telegram), then advance the simulation.</p></div>')

    # ---------------- Snapshot for the Telegram /status command ----------------

    bot.update_snapshot(
        f"📟 Status at D{day} {clock()}\n"
        f"Mode: {STEP_ID[mode]} {label(mode)}\n"
        f"Battery: {soc:.1f}% ({soc / 100 * BATTERY_CAPACITY / 1000:.2f} kWh) · {cur['temperature']}°C\n"
        f"Solar: {cur['solar_power']:.0f} W | Load: {cur['house_load']:.0f} W"
        + (f" (shed {cur['shed_load']:.0f} W)" if cur["shed_load"] else "") + "\n"
        f"Battery empty in: {tte}\n"
        + (f"Thermostat: {ss.th_mode} · heater {'ON' if c['heater_on'] else 'OFF'}\n"
           if ss.thermal_mode == THERMO else "")
        + f"Washing machine: {PROJECT_NAME[ss.ap_state]}\n"
        f"Tomorrow: {c['sky_text']}" + (f" → reserve, shed at {shed_soc}%" if c["reserve"] else "") + "\n"
        f"Live: {'ON' if ss.running else 'paused'} · Auto day: {'ON' if ss.auto_day else 'OFF'}\n"
        f"Load covered: {s['covered']:.1f}% · Saved: {s['saved']:.2f} {CURRENCY}"
    )


# ---------------- History tab ----------------

def history_tab():
    ss = st.session_state

    # Current (unsaved) day
    cur_df = current_day_df()
    html('<div class="cap" style="margin:6px 0 10px">Current day · not saved yet</div>')
    if cur_df.empty:
        st.caption("No data for the current day yet.")
    else:
        sm = summarize(cur_df, ss.tariff)
        st.caption(f"{len(cur_df)} simulated minutes · load covered {sm['covered']:.1f}% · "
                   f"saved {sm['saved']:.2f} {CURRENCY}. A day is saved automatically every 24 simulated hours.")
        b1, b2, b3, b4 = st.columns(4)
        b1.download_button("⬇ Report PDF", day_pdf(cur_df, ss.tariff, CURRENCY),
                           "solar_report_current.pdf", "application/pdf", use_container_width=True)
        b2.download_button("⬇ Data CSV", day_csv(cur_df), "solar_data_current.csv", "text/csv",
                           use_container_width=True)
        b3.button("💾 Save day now", on_click=save_current_day, use_container_width=True)
        b4.button("📨 Report to Telegram", on_click=send_report_telegram,
                  args=(cur_df, "Report so far"), use_container_width=True)

    # Saved days
    html('<div class="cap" style="margin:22px 0 10px">Saved days · SQLite</div>')
    days = db.load_days()
    if days.empty:
        st.info("No saved days yet. Turn on Auto day and press ⏭ 24 hours to make one.")
        return

    view = days.rename(columns={
        "id": "ID", "run_id": "Run", "day": "Day", "weather": "Weather",
        "covered": "Covered %", "solar_used_wh": "Solar used Wh", "unmet_wh": "Unmet Wh",
        "shed_wh": "Shed Wh", "saved": f"Saved {CURRENCY}", "emergencies": "Emergencies",
        "sheds": "Load sheds", "min_soc": "Min SOC %", "soh": "Health %",
    })[["ID", "Run", "Day", "Weather", "Covered %", "Solar used Wh", "Unmet Wh", "Shed Wh",
        f"Saved {CURRENCY}", "Emergencies", "Load sheds", "Min SOC %", "Health %"]]
    st.dataframe(view.round(2), hide_index=True, use_container_width=True)

    h1, h2 = st.columns(2)
    order = days.iloc[::-1]
    names = [f"#{i}" for i in order["id"]]
    fig = go.Figure()
    fig.add_bar(x=names, y=order["covered"], name="Load covered %", marker_color=TEAL)
    fig.update_layout(template="plotly_dark", height=280, paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                      margin=dict(l=10, r=10, t=40, b=30), yaxis=dict(range=[0, 105]),
                      title=dict(text="LOAD COVERED PER DAY", font=dict(family=MONO, size=12, color=MUT)))
    h1.plotly_chart(fig, use_container_width=True)
    fig2 = go.Figure()
    fig2.add_bar(x=names, y=order["saved"], name="Saved", marker_color=AMBER)
    fig2.add_bar(x=names, y=order["shed_wh"] / 1000, name="Shed kWh", marker_color=VIOLET)
    fig2.update_layout(template="plotly_dark", height=280, paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                       margin=dict(l=10, r=10, t=40, b=30), barmode="group",
                       title=dict(text=f"MONEY SAVED ({CURRENCY}) · SHED kWh",
                                  font=dict(family=MONO, size=12, color=MUT)))
    h2.plotly_chart(fig2, use_container_width=True)

    pick = st.selectbox("Open a saved day", days["id"].tolist(),
                        format_func=lambda i: f"#{i} · day {days.set_index('id').loc[i, 'day']} · "
                                              f"{days.set_index('id').loc[i, 'saved_at']}")
    mdf = db.load_minutes(pick)
    if not mdf.empty:
        f3 = go.Figure()
        f3.add_scatter(x=mdf["minute"], y=mdf["solar_power"], name="PV W", line=dict(color=AMBER))
        f3.add_scatter(x=mdf["minute"], y=mdf["house_load"], name="Load W", line=dict(color="#cbd5e1"))
        f3.add_scatter(x=mdf["minute"], y=mdf["battery_soc"], name="SOC %", yaxis="y2",
                       line=dict(color=TEAL, width=2.5))
        ticks = mdf["minute"].tolist()[::max(1, len(mdf) // 8)]
        f3.update_layout(template="plotly_dark", height=320, paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                         margin=dict(l=10, r=44, t=40, b=30),
                         xaxis=dict(tickvals=ticks, ticktext=[fmt_clock(int(m)) for m in ticks]),
                         yaxis2=dict(overlaying="y", side="right", range=[0, 100], ticksuffix="%"),
                         title=dict(text=f"DAY #{pick}", font=dict(family=MONO, size=12, color=MUT)))
        st.plotly_chart(f3, use_container_width=True)
        d1, d2 = st.columns(2)
        d1.download_button("⬇ PDF of this day", day_pdf(mdf, ss.tariff, CURRENCY),
                           f"solar_report_day{pick}.pdf", "application/pdf", use_container_width=True)
        d2.download_button("⬇ CSV of this day", day_csv(mdf), f"solar_data_day{pick}.csv",
                           "text/csv", use_container_width=True)

    with st.expander("Delete history"):
        sure = st.checkbox("Yes, delete every saved day")
        if st.button("Delete all", disabled=not sure):
            db.delete_all()
            rerun()


# ---------------- Verification tab ----------------

@st.cache_data(show_spinner="Running the safety checks…")
def run_verification(version=3):
    return verification.run_all()


def verification_tab():
    res = run_verification()
    sections = [
        ("Energy automaton · exhaustive input grid", res["energy"]),
        ("Reachability · breadth-first search", res["reach"]),
        ("Thermostat · hybrid automaton, no reset", res["thermal"]),
        ("Washing machine · timed automaton", res["timed"]),
    ]
    all_rules = [r for _, rules in sections for r in rules]
    checked = sum(r["checked"] for r in all_rules)
    failed = [r for r in all_rules if r["violations"] and not r.get("expected_weakness")]
    weak = [r for r in all_rules if r["violations"] and r.get("expected_weakness")]

    col = TEAL if not failed else RED
    html(f"""
    <div class="status" style="background:{col}12;border-color:{col}66">
      <span class="cap" style="color:{col}">{'✓ All safety rules hold' if not failed else '✗ Some rules failed'}</span>
      <p>{len(all_rules) - len(failed) - len(weak)} of {len(all_rules)} rules passed on
         <b>{checked:,}</b> checked cases. {len(weak)} known weakness of the original question model
         was found and fixed in the project.</p>
    </div>""")

    for title, rules in sections:
        rows = ""
        for r in rules:
            if not r["violations"]:
                icon, c_ = "✓", TEAL
            elif r.get("expected_weakness"):
                icon, c_ = "⚠", AMBER
            else:
                icon, c_ = "✗", RED
            ex = f'<br><span class="t">{r["example"]}</span>' if r["example"] else ""
            rows += (f'<div class="lrow" style="grid-template-columns:34px 1.1fr 1.6fr 120px 90px;'
                     f'font-family:Inter,sans-serif;font-size:14px">'
                     f'<span style="color:{c_};font-weight:700">{icon}</span><span>{r["rule"]}</span>'
                     f'<span class="t">{r["description"]}{ex}</span>'
                     f'<span class="mono">{r["checked"]:,} case{"s" if r["checked"] != 1 else ""}</span>'
                     f'<span class="mono" style="color:{c_}">{r["violations"]} ✗</span></div>')
        html(f'<div class="panel"><div class="ph"><span class="cap">{title}</span></div>{rows}</div>')

    # Transition table found by the search
    found = set(map(tuple, res["edges"]))
    head = "".join(f'<span class="k" style="color:{COLORS[s]}">{STEP_ID[s]}</span>' for s in STATES)
    body = ""
    for a in STATES:
        cells = ""
        for b in STATES:
            if a == b:
                cells += '<span class="t">·</span>'
            elif (a, b) in verification.DIAGRAM_EDGES:
                cells += f'<span style="color:{TEAL}">✓ drawn</span>'
            elif (a, b) in found:
                cells += f'<span style="color:{AMBER}">● direct</span>'
            else:
                cells += '<span class="t">—</span>'
        body += (f'<div class="lrow" style="grid-template-columns:150px repeat(5,1fr)">'
                 f'<span class="k" style="color:{COLORS[a]}">{STEP_ID[a]} {label(a)}</span>{cells}</div>')
    html(f'<div class="panel"><div class="ph"><span class="cap">Transition table · from (rows) → to (columns)</span>'
         f'<span class="hint">✓ drawn in the diagram · ● real but not drawn (keeps the diagram readable) · — impossible</span></div>'
         f'<div class="lrow" style="grid-template-columns:150px repeat(5,1fr)"><span></span>{head}</div>{body}</div>')


# ---------------- Theory tab: phase portraits ----------------

def segments(fig, x, y, step_modes, colors, names=None, width=2.5, showlegend=True, break_on_drop=False):
    """
    Draw a trajectory with one colour per mode. step_modes[i] is the mode
    during the step from point i to point i+1, so the line stays continuous.
    break_on_drop: do not draw a step where y falls sharply (a clock reset).
    """
    for m, col in colors.items():
        xs, ys = [], []
        for i, sm in enumerate(step_modes):
            if sm != m or i + 1 >= len(x):
                continue
            if break_on_drop and y[i + 1] < y[i] - 1:
                continue
            xs += [x[i], x[i + 1], None]
            ys += [y[i], y[i + 1], None]
        if xs:
            fig.add_scatter(x=xs, y=ys, mode="lines", name=(names or {}).get(m, m),
                            line=dict(color=col, width=width), connectgaps=False, showlegend=showlegend)


def theory_tab():
    ss = st.session_state

    # 1. Energy automaton: phase portrait in the (SOC, temperature) plane
    html('<div class="cap" style="margin:6px 0 10px">1 · Energy automaton · phase portrait (SOC, net power ΔP = solar − load)</div>')
    if ss.history:
        hdf = pd.DataFrame(ss.history).tail(3 * DAY)
        src = "your simulation (last 3 days)"
    else:
        from simulation import run_simulation
        hdf = run_simulation()
        src = "a sample clear day (press ⏭ 24 hours to see your own)"
    fp = go.Figure()
    dp = (hdf["solar_power"] - hdf["house_load"]).tolist()
    segments(fp, hdf["battery_soc"].tolist(), dp, hdf["mode"].tolist()[1:],
             COLORS, {s: f"{STEP_ID[s]} {label(s)}" for s in STATES})
    for x_, col, txt in ((SOC_LOW, RED, "trip 15%"), (SOC_RECOVER, AMBER, "recover 20%"),
                         (SHED_SOC, VIOLET, "shed 40%"), (SHED_SOC_RESERVE, VIOLET, "reserve 60%")):
        fp.add_vline(x=x_, line=dict(color=col, width=1, dash="dash"),
                     annotation_text=txt, annotation_font=dict(color=col, size=10))
    fp.add_hline(y=0, line=dict(color=TXT, width=1, dash="dot"),
                 annotation_text="Es = L", annotation_font=dict(color=TXT, size=10))
    base_layout_simple(fp, f"SOC vs NET POWER · {src}", 380)
    fp.update_layout(xaxis=dict(title="SOC %", range=[0, 101]), yaxis=dict(title="ΔP = solar − load (W)"))
    st.plotly_chart(fp, use_container_width=True)
    st.caption("Each colour is a mode; the dashed lines are the guards (SOC levels, and ΔP = 0 is Es = L). "
               "Above the dotted line the battery charges (SOC moves right), below it discharges (moves left). "
               "The colour changes exactly where the trajectory hits a guard: the discrete jump.")

    # 2. Thermostat
    html('<div class="cap" style="margin:22px 0 10px">2 · Thermostat · hybrid automaton without reset</div>')
    tc1, tc2 = st.columns([1, 1])
    a_at = tc1.slider("Heat-now (a) at time", 0, 40, 20, help="0 = no override")
    heat = tc2.slider("Outside heat (°C/min)", 0.0, 0.6, 0.0, 0.1)
    trace = thermal.simulate(40, a_times=[a_at] if a_at else [], extra_heat=heat)
    tt = [x[0] for x in trace]
    s_vals = [x[2] for x in trace]
    m_flow = [trace[i + 1][1] for i in range(len(trace) - 1)]
    g1, g2 = st.columns([1.4, 1])
    f1 = go.Figure()
    segments(f1, tt, s_vals, m_flow, TH_COLORS, {"HEATING": "Heating ṡ=+1", "COOLING": "Cooling ṡ=−0.5"})
    for lvl in (thermal.S_LOW, thermal.S_HIGH):
        f1.add_hline(y=lvl, line=dict(color=MUT, width=1, dash="dot"))
    if a_at:
        f1.add_vline(x=a_at, line=dict(color=VIOLET, width=1.5), annotation_text="a",
                     annotation_font=dict(color=VIOLET))
    base_layout_simple(f1, "s(t) · CONTINUOUS ACROSS MODE CHANGES", 320)
    f1.update_layout(xaxis=dict(title="time (min)"), yaxis=dict(title="°C"))
    g1.plotly_chart(f1, use_container_width=True)
    f2 = go.Figure()
    rates = [thermal.RATE_HEAT + heat if m == "HEATING" else thermal.RATE_COOL + heat for m in m_flow]
    for m, col in TH_COLORS.items():
        xs, ys = [], []
        for i, mm in enumerate(m_flow):
            if mm == m:
                xs += [s_vals[i], s_vals[i + 1], None]
                ys += [rates[i], rates[i], None]
        f2.add_scatter(x=xs, y=ys, mode="lines", line=dict(color=col, width=4), showlegend=False)
    for i in range(1, len(m_flow)):
        if m_flow[i] != m_flow[i - 1]:          # discrete jump: s stays, ds/dt changes
            f2.add_annotation(x=s_vals[i], y=rates[i], ax=s_vals[i], ay=rates[i - 1],
                              xref="x", yref="y", axref="x", ayref="y", showarrow=True,
                              arrowhead=3, arrowsize=1.2, arrowcolor=TXT, text="")
    base_layout_simple(f2, "PHASE PLANE · s vs ds/dt (hysteresis loop)", 320)
    f2.update_layout(xaxis=dict(title="s (°C)"), yaxis=dict(title="ds/dt", zeroline=True))
    g2.plotly_chart(f2, use_container_width=True)
    st.caption("No reset: after a, heating restarts from the current temperature, not from 18 °C. "
               "Period without a: 4 min heating + 8 min cooling = 12 min, heater on 1/3 of the time.")

    # 3. Timed automaton replay
    html('<div class="cap" style="margin:22px 0 10px">3 · Timed automaton · the traffic-light question replayed</div>')
    txt = st.text_input("Pedestrian arrival times (s)", "40, 100, 140, 225, 330")
    try:
        arrivals = sorted({int(v) for v in txt.replace(";", ",").split(",") if v.strip()})
    except ValueError:
        st.error("Write whole numbers separated by commas.")
        return
    rows, trace = appliance.replay(arrivals)
    t1, t2 = st.columns([1, 1.6])
    tbl = pd.DataFrame([{"Pedestrian": f"P{i + 1}", "Arrival (s)": a,
                         "Waiting (s)": w if w is not None else "—", "Note": n}
                        for i, (a, w, n) in enumerate(rows)])
    t1.dataframe(tbl, hide_index=True, use_container_width=True)
    ft = go.Figure()
    segments(ft, [x[0] for x in trace], [x[2] for x in trace], [x[1] for x in trace][1:], AP_COLORS,
             {"RED": "red", "GREEN": "green", "PENDING": "pending", "YELLOW": "yellow"}, break_on_drop=True)
    for a in arrivals:
        ft.add_vline(x=a, line=dict(color=VIOLET, width=1, dash="dot"))
    base_layout_simple(ft, "CLOCK x(t) · COLOUR = STATE · DOTTED = ARRIVAL", 320)
    ft.update_layout(xaxis=dict(title="t (s)"), yaxis=dict(title="x (s)"))
    t2.plotly_chart(ft, use_container_width=True)
    st.caption("Same code as the washing machine: RED = running, GREEN = ready, PENDING = wait for the "
               "20-unit gap (clock not reset), YELLOW = 4-unit check.")

    # 4. ML load forecast
    html('<div class="cap" style="margin:22px 0 10px">4 · ML load forecast · ridge regression</div>')
    ml = ss.get("ml")
    if not ml:
        st.info(f"Needs at least 2 saved days in the same run (have {ss.get('ml_days', 0)}). "
                "Turn on Auto day + load variation and press ⏭ 24 hours a few times.")
        return
    cmp = forecast_ml.comparison_frame(ml["model"], ml["days"])
    fm = go.Figure()
    fm.add_bar(x=list(range(24)), y=ml["pred"], name="tomorrow (forecast)", marker_color=VIOLET, opacity=.55)
    if not cmp.empty:
        fm.add_scatter(x=cmp["hour"], y=cmp["actual"], name="last day (actual)", line=dict(color=TXT, width=2))
        fm.add_scatter(x=cmp["hour"], y=cmp["predicted"], name="last day (model)",
                       line=dict(color=AMBER, width=2, dash="dash"))
    base_layout_simple(fm, f"HOURLY LOAD (W) · {ml['n_days']} DAYS LEARNED", 320)
    fm.update_layout(xaxis=dict(title="hour of day"), yaxis=dict(title="W"))
    st.plotly_chart(fm, use_container_width=True)
    mae = (f"Hold-out error (last day, not used in training): ±{ml['mae']:.0f} W per hour."
           if ml["mae"] is not None else "Save one more day to measure the error on unseen data.")
    st.caption(f"Tomorrow ≈ {ml['tomorrow_wh'] / 1000:.2f} kWh. {mae} The Smart reserve uses it: "
               "if tomorrow's load is bigger than tomorrow's solar, shedding starts earlier.")


def base_layout_simple(fig, title, height):
    fig.update_layout(
        template="plotly_dark", height=height, paper_bgcolor=PANEL, plot_bgcolor=PANEL,
        margin=dict(l=10, r=20, t=50, b=40),
        font=dict(family=MONO, color=MUT, size=12),
        title=dict(text=title, font=dict(family=MONO, size=12, color=MUT), x=0.01),
        legend=dict(orientation="h", y=-0.2, x=0, font=dict(family="Inter, sans-serif", color=TXT)),
        xaxis=dict(gridcolor="rgba(255,255,255,.05)", zeroline=False),
        yaxis=dict(gridcolor="rgba(255,255,255,.06)", zeroline=False),
    )
    return fig


# ---------------- Layout + live refresh ----------------
# Only the dashboard refreshes (st.fragment); the sidebar and
# the rest of the page stay put, so old copies of sections never pile up.

tab_live, tab_ver, tab_theory, tab_hist = st.tabs(
    ["Live dashboard", "Verification", "Theory & phase portraits", "History & reports"])

fragment = getattr(st, "fragment", None)

with tab_live:
    if fragment:
        every = 1 if st.session_state.running else (2 if bot_active else None)
        fragment(run_every=every)(dashboard)()
    else:
        # Very old Streamlit (< 1.37): fall back to a full-page refresh
        dashboard()

with tab_ver:
    verification_tab()

with tab_theory:
    theory_tab()

with tab_hist:
    history_tab()

if not fragment and st.session_state.running:
    time.sleep(1)
    rerun()
