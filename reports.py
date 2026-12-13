"""
reports.py - Daily report as CSV and PDF (fpdf2)
"""
from datetime import datetime

from fpdf import FPDF

from metrics import summarize
from profiles import START_HOUR

STATE_RGB = {
    "CHARGING": (60, 201, 168), "DISCHARGING": (96, 165, 250), "IDLE": (245, 183, 64),
    "EMERGENCY": (229, 72, 77), "LOAD_SHED": (167, 139, 250),
}

CSV_COLUMNS = [
    "minute", "clock", "mode", "solar_power", "house_load", "critical_load",
    "shed_load", "solar_to_house", "charging_power", "discharging_power",
    "unmet_load", "excess_solar", "battery_soc", "temperature",
    "th_mode", "heater_on", "ap_state", "appliance_on", "grid_import", "grid_export",
]


def sim_clock(minute):
    m = START_HOUR * 60 + int(minute)
    return f"D{m // 1440 + 1} {(m // 60) % 24:02d}:{m % 60:02d}"


def day_csv(df):
    out = df.copy()
    out["clock"] = out["minute"].map(sim_clock)
    cols = [c for c in CSV_COLUMNS if c in out]
    return out[cols].to_csv(index=False).encode("utf-8")


def summary_text(df, tariff, currency="EGP", title="Daily report"):
    s = summarize(df, tariff)
    first, last = df["minute"].iloc[0], df["minute"].iloc[-1]
    return (
        f"📊 {title}: Smart Solar\n"
        f"Period: {sim_clock(first - 1)} → {sim_clock(last)}\n"
        f"Load covered: {s['covered']:.1f}%\n"
        f"Solar used: {s['solar_used_wh'] / 1000:.2f} kWh\n"
        f"Unmet: {s['unmet_wh']:.0f} Wh | Shed: {s['shed_wh']:.0f} Wh\n"
        f"Money saved: {s['saved']:.2f} {currency}\n"
        f"SOC: min {s['min_soc']:.1f}% / max {s['max_soc']:.1f}%\n"
        f"Emergencies: {s['emergencies']} | Load-shed events: {s['sheds']}\n"
        f"Battery health: {s['soh']:.2f}% ({s['cycles']:.2f} cycles)"
    )


def day_pdf(df, tariff, currency="EGP", title="Smart Solar EMS - Daily report"):
    s = summarize(df, tariff)
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    first, last = df["minute"].iloc[0], df["minute"].iloc[-1]
    pdf.set_text_color(100)
    pdf.cell(0, 6, f"Simulated period: {sim_clock(first - 1)} to {sim_clock(last)}   |   "
                   f"Generated {datetime.now():%Y-%m-%d %H:%M}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.ln(4)

    # KPI table
    rows = [
        ("Load covered", f"{s['covered']:.1f} %"),
        ("Total load", f"{s['load_wh'] / 1000:.2f} kWh"),
        ("Solar produced", f"{s['solar_wh'] / 1000:.2f} kWh"),
        ("Solar used", f"{s['solar_used_wh'] / 1000:.2f} kWh"),
        ("Unmet energy", f"{s['unmet_wh']:.0f} Wh"),
        ("Shed (non-critical) energy", f"{s['shed_wh']:.0f} Wh"),
        ("Money saved", f"{s['saved']:.2f} {currency}  (tariff {tariff:.2f} {currency}/kWh)"),
        ("Battery SOC min / max", f"{s['min_soc']:.1f} % / {s['max_soc']:.1f} %"),
        ("Max temperature", f"{s['max_temp']:.0f} C"),
        ("Transitions / emergencies / load-shed events",
         f"{s['transitions']} / {s['emergencies']} / {s['sheds']}"),
        ("Battery health (simplified)", f"{s['soh']:.2f} %  ({s['cycles']:.2f} equivalent cycles)"),
    ]
    if "heater_on" in df and df["heater_on"].notna().any():
        rows.append(("Battery heater on (thermostat)", f"{100 * df['heater_on'].fillna(0).mean():.0f} % of the time"))
    if "appliance_on" in df and df["appliance_on"].notna().any():
        starts = int(((df["appliance_on"].fillna(0).diff() > 0)).sum())
        rows.append(("Washing machine", f"{starts} start(s), "
                                         f"{df['appliance_on'].fillna(0).sum():.0f} min running"))
    if "grid_import" in df and df["grid_import"].fillna(0).sum() + df["grid_export"].fillna(0).sum() > 0:
        rows.append(("Grid import / export", f"{s['import_wh'] / 1000:.2f} / {s['export_wh'] / 1000:.2f} kWh"))
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Key figures", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for i, (k, v) in enumerate(rows):
        pdf.set_fill_color(242, 245, 248) if i % 2 == 0 else pdf.set_fill_color(255, 255, 255)
        pdf.cell(95, 7, k, fill=True)
        pdf.cell(0, 7, v, fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Time in each mode
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Time in each mode", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    x0, w = pdf.l_margin + 45, 120
    for mode, rgb in STATE_RGB.items():
        share = s["mode_share"].get(mode, 0.0)
        y = pdf.get_y()
        pdf.cell(45, 6, mode)
        pdf.set_fill_color(*rgb)
        if share > 0:
            pdf.rect(x0, y + 1, w * share / 100, 4, style="F")
        pdf.set_xy(x0 + w + 3, y)
        pdf.cell(0, 6, f"{share:.0f} %", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # SOC chart
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Battery SOC over the day (%)", new_x="LMARGIN", new_y="NEXT")
    cx, cy, cw, ch = pdf.l_margin + 8, pdf.get_y() + 2, 170, 50
    pdf.set_draw_color(200)
    pdf.set_font("Helvetica", "", 8)
    for lvl in (0, 25, 50, 75, 100):
        yy = cy + ch - ch * lvl / 100
        pdf.line(cx, yy, cx + cw, yy)
        pdf.set_xy(cx - 9, yy - 2)
        pdf.cell(8, 4, str(lvl), align="R")
    socs = df["battery_soc"].tolist()
    modes = df["mode"].tolist()
    n = max(1, len(socs) - 1)
    pdf.set_line_width(0.6)
    for i in range(len(socs) - 1):
        pdf.set_draw_color(*STATE_RGB.get(modes[i + 1], (60, 60, 60)))
        pdf.line(cx + cw * i / n, cy + ch - ch * socs[i] / 100,
                 cx + cw * (i + 1) / n, cy + ch - ch * socs[i + 1] / 100)
    pdf.set_line_width(0.2)
    pdf.set_xy(cx, cy + ch + 2)
    pdf.set_text_color(100)
    pdf.cell(cw / 2, 4, sim_clock(first - 1))
    pdf.cell(cw / 2, 4, sim_clock(last), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, "Line colour = active mode (teal charging, blue discharging, amber idle, "
                   "violet load shed, red emergency)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.ln(3)

    # Mode changes
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Mode changes", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    events = [(df["minute"].iloc[i], modes[i - 1], modes[i])
              for i in range(1, len(modes)) if modes[i] != modes[i - 1]]
    if not events:
        pdf.cell(0, 6, "No mode changes in this period.", new_x="LMARGIN", new_y="NEXT")
    for m, a, b in events[:60]:
        pdf.cell(0, 5, f"{sim_clock(m - 1)}   {a} -> {b}", new_x="LMARGIN", new_y="NEXT")
    if len(events) > 60:
        pdf.cell(0, 5, f"... and {len(events) - 60} more", new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())
