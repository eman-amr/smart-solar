from energy_model import simulate_energy

result = simulate_energy(
    solar_power=800,
    house_load=300,
    soc=50,
    temperature=30
)

for key, value in result.items():
    print(f"{key}: {value}")
