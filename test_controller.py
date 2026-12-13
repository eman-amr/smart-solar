from controller import controller_step

result = controller_step(
    "IDLE",      # previous state
    800,         # solar power (W)
    300,         # house load (W)
    50,          # battery SOC (%)
    30           # temperature (°C)
)

print("Current System Mode:", result["mode"])
print("Reason:", result["reason"])
