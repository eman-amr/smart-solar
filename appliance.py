"""
appliance.py - Heavy-appliance requests as a timed automaton (Question: traffic light)

The traffic-light automaton, with the same structure and timing rules:

    RED      --[ x >= 55 / sigG,  x := 0 ]-->                GREEN
    GREEN    --[ pedestrian & x <  20 ]-->                   PENDING   (x NOT reset)
    GREEN    --[ pedestrian & x >= 20 / sigY,  x := 0 ]-->   YELLOW
    PENDING  --[ x >= 20 / sigY,  x := 0 ]-->                YELLOW
    YELLOW   --[ x >= 4  / sigR,  x := 0 ]-->                RED

In the solar project (one time unit = one simulated minute):

    RED      = RUNNING  the washing machine runs its 55-minute cycle
    GREEN    = READY    nothing running; a new start needs 20 min since the last one
    PENDING  = WAIT     request accepted, waiting for the 20-minute gap (relay rest)
    YELLOW   = CHECK    4-minute pre-start check
    pedestrian = a "run the washing machine" request

Composition with the energy automaton: CHECK -> RUNNING also needs the battery
to allow it (no LOAD_SHED / EMERGENCY, enough charge). Without that extra
guard (allowed=True) this is exactly the question's automaton.
"""
T_RUN = 55          # RED / RUNNING duration
T_MIN_GREEN = 20    # minimum GREEN / READY time before a start
T_CHECK = 4         # YELLOW / CHECK duration
APPLIANCE_W = 500   # W the washing machine draws while RUNNING (non-critical)

PROJECT_NAME = {"RED": "RUNNING", "GREEN": "READY", "PENDING": "WAIT", "YELLOW": "CHECK"}
STATES = ["RED", "GREEN", "PENDING", "YELLOW"]


def ta_step(state, x, request=False, allowed=True, dt=1):
    """
    One step of the timed automaton.

    1. time-triggered transitions (guards on the clock x)
    2. the input (request / pedestrian)
    3. time passes: x grows by dt
    Returns (state, x, events) with events from "sigG", "sigY", "sigR", "pending".
    """
    events = []
    if state == "RED" and x >= T_RUN:
        state, x = "GREEN", 0
        events.append("sigG")
    elif state == "PENDING" and x >= T_MIN_GREEN:
        state, x = "YELLOW", 0
        events.append("sigY")
    elif state == "YELLOW" and x >= T_CHECK and allowed:
        state, x = "RED", 0
        events.append("sigR")

    if request and state == "GREEN":
        if x < T_MIN_GREEN:
            state = "PENDING"            # the timer is NOT reset
            events.append("pending")
        else:
            state, x = "YELLOW", 0
            events.append("sigY")

    return state, x + dt, events


class RequestLog:
    """
    Waiting times with the classroom convention:
    waiting time = time until the next RED; an arrival during RED waits 0
    and is not stored as a pending request.
    """

    def __init__(self):
        self.queue = []        # arrival times still waiting
        self.rows = []         # [arrival, waiting time or None, note]

    def arrive(self, t, state):
        if state == "RED":
            self.rows.append([t, 0, "during RED / already running"])
        else:
            self.queue.append(t)
            self.rows.append([t, None, "waiting"])

    def served(self, t):
        for arrival in self.queue:
            for row in self.rows:
                if row[0] == arrival and row[1] is None:
                    row[1], row[2] = t - arrival, "served"
                    break
        self.queue = []


def replay(arrivals, horizon=None):
    """
    Re-run the question exactly: start in RED with x = 0 at t = 0, one step per second.
    Returns (rows, trace): rows = [arrival, waiting, note], trace = [(t, state, x)].
    """
    arrivals = sorted(arrivals)
    horizon = horizon or (max(arrivals) + T_RUN + T_MIN_GREEN + T_CHECK + 10)
    state, x, log, trace = "RED", 0, RequestLog(), []
    for t in range(horizon + 1):
        req = t in arrivals
        # same step as ta_step, but the arrival is logged against the state it meets
        events = []
        if state == "RED" and x >= T_RUN:
            state, x = "GREEN", 0
        elif state == "PENDING" and x >= T_MIN_GREEN:
            state, x = "YELLOW", 0
        elif state == "YELLOW" and x >= T_CHECK:
            state, x = "RED", 0
            events.append("sigR")
        if "sigR" in events:
            log.served(t)
        if req:
            log.arrive(t, state)
            if state == "GREEN":
                state, x, _ = ta_step(state, x, request=True, dt=0)
        trace.append((t, state, x))
        x += 1
    return log.rows, trace
