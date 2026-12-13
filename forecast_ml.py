"""
forecast_ml.py - Machine-learning forecast of tomorrow's house load

Model: ridge (L2-regularised linear) regression, trained on the saved days in
the SQLite history. For every hour h of the day:

    load_tomorrow[h] = w_h  +  v * load_today[h]

w_h is a learned "usual load at hour h" (one-hot feature per hour) and v says
how much today's level carries over to tomorrow. Needs at least 2 saved days;
with 3 or more the error (MAE) is measured on the last day, which the model
did not see while training.
"""
import numpy as np
import pandas as pd

from profiles import START_HOUR

RIDGE = 1.0


def hourly_vector(minutes_df):
    """Mean total load (W) for each clock hour 0..23 of one saved day."""
    m = minutes_df["minute"].astype(int) - 1
    hour = ((START_HOUR * 60 + m) % (24 * 60)) // 60
    v = minutes_df.groupby(hour)["house_load"].mean().reindex(range(24))
    return v.interpolate(limit_direction="both").fillna(0).to_numpy(dtype=float)


def _features(prev):
    X = np.zeros((24, 26))
    X[np.arange(24), np.arange(24)] = 1.0      # one-hot hour
    X[:, 24] = prev / 1000                      # today's load at that hour (kW)
    X[:, 25] = prev.mean() / 1000               # today's overall level (kW)
    return X


def _fit(pairs):
    X = np.vstack([_features(p) for p, _ in pairs])
    y = np.concatenate([n for _, n in pairs])
    A = X.T @ X + RIDGE * np.eye(X.shape[1])
    return np.linalg.solve(A, X.T @ y)


def train(days):
    """
    days : list of (run_id, 24-vector) in time order.
    Returns a model dict or None when there is not enough data.
    """
    pairs = [(a[1], b[1]) for a, b in zip(days, days[1:]) if a[0] == b[0]]
    if not pairs:
        return None

    mae = None
    if len(pairs) >= 2:       # hold out the last pair to measure the error
        w_test = _fit(pairs[:-1])
        prev, actual = pairs[-1]
        pred = _features(prev) @ w_test
        mae = float(np.mean(np.abs(pred - actual)))

    w = _fit(pairs)
    return {"w": w, "pairs": len(pairs), "mae_w": mae, "last": days[-1][1]}


def predict(model, today=None):
    """24 hourly loads (W) for tomorrow."""
    prev = model["last"] if today is None else today
    return np.clip(_features(prev) @ model["w"], 0, None)


def days_from_db(days_df, load_minutes):
    """Build the training list from db.load_days() / db.load_minutes()."""
    out = []
    for _, row in days_df.sort_values("id").iterrows():
        mdf = load_minutes(int(row["id"]))
        if len(mdf) >= 12 * 60:          # only (nearly) full days
            out.append((row["run_id"], hourly_vector(mdf)))
    return out


def comparison_frame(model, days):
    """Actual vs predicted (hold-out) for the last saved day, for a chart."""
    if not model or len(days) < 2:
        return pd.DataFrame()
    prev, actual = days[-2][1], days[-1][1]
    return pd.DataFrame({"hour": range(24), "actual": actual,
                         "predicted": predict(model, prev)})
