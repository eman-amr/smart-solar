"""
thermal.py - Battery thermal management: the hybrid thermostat (Question 2)

    continuous variable : s (battery temperature, C)    s(0) := 18
    input  a : pure  (heat-now override)
    output b : pure  (heater off)

    HEATING  ds/dt = +1      --[ s = 22 / b ]-->      COOLING
    COOLING  ds/dt = -0.5    --[ a  or  s = 18 ]-->   HEATING

No transition resets s: the temperature is continuous across mode changes.
One time unit = one simulated minute.

Implementation note: the guards are written as s >= 22 and s <= 18, not "=".
With "=" an override a that arrives exactly at s = 22 sends the system back
to HEATING with s already at 22; s then grows past 22 and the guard "s = 22"
can never be true again, so the heater would never switch off.

A second weakness, found by verification.py: if a arrives again and again
while s is already near 22, every override adds a little heat and s creeps
above 22 without limit. The project therefore ignores a when s >= 22
(safe_override=True). With safe_override=False you get the question's model.
"""
S_LOW = 18           # C  -> heater on
S_HIGH = 22          # C  -> heater off (output b)
S_INIT = 18          # C  s(0)
RATE_HEAT = 1.0      # C per minute in HEATING
RATE_COOL = -0.5     # C per minute in COOLING
HEATER_W = 60        # W the battery heater draws (a critical load)
S_MAX_HEATWAVE = 60  # C  with outside heat the box can't get hotter than the heat wave itself

MODES = ["HEATING", "COOLING"]


def thermostat_step(mode, s, a=False, dt=1.0, extra_heat=0.0, safe_override=True):
    """
    One step of the thermostat.

    1. discrete transition (guards are checked at the current s)
    2. continuous flow for dt (no reset: s keeps its value)

    extra_heat : outside heat on the battery box in C/min (0 = the
                 question's model). A heat wave makes COOLING too weak.
    Returns (mode, s, events); events can hold "b" (heater off),
    "a" (override switched the heater on) and "low" (s reached S_LOW).
    """
    events = []
    if mode == "HEATING" and s >= S_HIGH:
        mode = "COOLING"
        events.append("b")
    elif mode == "COOLING" and ((a and (s < S_HIGH or not safe_override)) or s <= S_LOW):
        mode = "HEATING"
        events.append("a" if a and s > S_LOW else "low")

    rate = (RATE_HEAT if mode == "HEATING" else RATE_COOL) + extra_heat
    s = s + rate * dt
    if extra_heat > 0:
        s = min(s, S_MAX_HEATWAVE)
    return mode, s, events


def simulate(minutes, a_times=(), extra_heat=0.0, mode="HEATING", s=S_INIT, safe_override=True):
    """Trace of the thermostat: list of (t, mode, s, events). a_times = override instants."""
    a_times = set(a_times)
    trace = [(0, mode, s, [])]
    for t in range(minutes):
        mode, s, ev = thermostat_step(mode, s, a=t in a_times, extra_heat=extra_heat,
                                      safe_override=safe_override)
        trace.append((t + 1, mode, s, ev))
    return trace
