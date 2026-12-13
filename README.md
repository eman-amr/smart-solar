# Smart Solar Energy Management System

Hybrid-automaton controller for a home solar + battery system, with an
interactive Streamlit dashboard, a live weather forecast, load shedding,
a two-way Telegram bot, daily reports and a saved history.

## Files

| File | What it does |
|---|---|
| `app.py` | Dashboard (run this) |
| `controller.py` | Energy hybrid automaton: 5 states, guards, transitions |
| `thermal.py` | Battery thermostat: hybrid automaton without reset (Question 2) |
| `appliance.py` | Washing-machine requests: timed automaton (traffic-light question) |
| `verification.py` | Safety checks, reachability, transition table |
| `forecast_ml.py` | ML (ridge regression) forecast of tomorrow's load |
| `energy_model.py` | One-minute battery / power-flow model (efficiency drops when hot or cold) |
| `profiles.py` | 24-hour day: sun curve + house load (total and critical) |
| `weather.py` | Live forecast from Open-Meteo (free, no key) |
| `metrics.py` | KPIs, money saved, battery health, time until empty |
| `reports.py` | Daily report as PDF and CSV |
| `db.py` | SQLite history (`solar_history.db`) |
| `bot.py` | Two-way Telegram bot (commands + buttons) |
| `notifier.py` | Sends Telegram messages and files |
| `simulation.py` | 24-hour offline simulation with the same controller, saves `simulation_results.csv` |
| `test_automaton.py` | Automatic tests (pytest) |
| `test_controller.py` / `test_energy.py` | Quick print checks |
| `test_telegram.py` | Checks the Telegram setup step by step |
| `.streamlit/config.toml` | Dashboard theme |
| `.streamlit/secrets.toml` | Telegram token and chat id |

## Setup

```
pip install -r requirements.txt
```

Put your bot token in `.streamlit/secrets.toml`, open the bot in Telegram and
press **Start**, then check it (with the dashboard closed, because the bot
also reads Telegram updates):

```
python test_telegram.py
```

## Run

```
python -m streamlit run app.py      # dashboard
python simulation.py                # offline sunny day
python simulation.py --cloudy       # offline cloudy day with forecast reserve
python -m pytest -q                 # automatic tests (20)
```

## States

| State | Enters when | Leaves when |
|---|---|---|
| S1 CHARGING | solar > load | solar ≤ load, or battery full |
| S2 DISCHARGING | solar < load | solar ≥ load, or SOC < shed level |
| S3 IDLE | battery full, or solar = load | solar ≠ load |
| S4 EMERGENCY | T > 50 °C, or SOC < 15 % with solar ≤ load | T ≤ 45 °C and (SOC ≥ 20 % or solar > load) |
| S5 LOAD SHED | solar < load and SOC < shed level (40 %, or 60 % before a cloudy day) | SOC ≥ shed level + 5 %, or solar > load |

In **S5 LOAD SHED** the non-critical loads (AC, washing machine, TV) are switched
off and the battery feeds only the critical ones (fridge, lights, router).

## New features

- **Auto day profile**: the sun rises at 06:00, peaks at noon and sets at 18:00; the
  house uses more in the evening. With *Live forecast* the sun follows the real
  hourly irradiance of the chosen city (3-day forecast).
- **Smart reserve**: if tomorrow looks cloudy (≥ 60 % daytime cloud), load shedding
  starts earlier (60 % instead of 40 %) to keep energy for tomorrow.
- **Telegram bot**: send `/menu` to your bot. Commands: `/status`, `/report`,
  `/sunny`, `/cloudy`, `/highload`, `/lowbattery`, `/step`, `/live`, `/auto`.
  Only the `chat_id` in `secrets.toml` is obeyed.
- **Messages**: EMERGENCY / RECOVERED, LOAD SHEDDING / LOADS RESTORED, your custom
  limits, and a daily report (text + PDF + CSV) every 24 simulated hours.
- **Money & battery**: money saved (set your tariff in the sidebar), time until the
  battery reaches the trip level, battery health and equivalent cycles
  (simplified, illustrative model).
- **Battery thermostat (Question 2)**: s(0) = 18 °C, heating +1 °C/min until 22 °C (output b:
  heater off), cooling −0.5 °C/min until 18 °C or a heat-now command (input a). No reset, so the
  temperature is continuous. The 60 W heater is a critical load, so the two automata affect each
  other. Guards are `s ≥ 22` / `s ≤ 18` (not `=`), and a is ignored at s ≥ 22: the verification
  shows that the question's model overheats when a is pressed again and again.
- **Washing machine (traffic-light question)**: RUNNING 55 min (red), READY (green), WAIT for the
  20-minute gap without resetting the clock (pending), CHECK 4 min (yellow). It only starts when the
  energy automaton allows it. The Theory tab replays the question: waits 0, 4, 0, 4, 4 s.
- **Verification tab**: about 1.4 million checked cases, all safety rules, reachability of all 5
  modes and the full transition table.
- **Theory tab**: phase portraits (SOC vs net power, thermostat s(t) and its hysteresis loop, the
  timed automaton's clock) and the ML forecast chart.
- **ML load forecast**: learns from saved days; the Smart reserve also starts shedding early when
  tomorrow's predicted load is bigger than tomorrow's solar.
- **Grid connection (optional)**: buys what solar and the battery cannot give, sells wasted solar,
  shows the bill and self-sufficiency.
- **Damietta** added to the forecast locations.
- **History & reports tab**: every simulated day is saved to SQLite; open any day,
  see its charts, download its PDF / CSV.

The day profile is sized for the 2 kWh battery: a clear day charges it to 100 %,
the evening ends in load shedding and the last hours before sunrise can reach
EMERGENCY. A bigger battery (`BATTERY_CAPACITY` in `energy_model.py`) removes that.
