FLASH = set(range(6, 12))
STRAP = {0, 2, 5, 12, 15}
INPUT_ONLY = set(range(34, 40))
PSRAM_WROVER = {16, 17}
VALID = set(range(0, 40)) - {20, 24, 28, 29, 30, 31}

boards = {
 "Charm (classic ESP32 DevKit)": {
   "BTN": (27, "in"), "I2S_BCLK": (14, "out"), "I2S_WS": (13, "out"),
   "MIC_DIN": (33, "in"), "SPK_DOUT": (32, "out"),
   "I2C_SDA": (21, "io"), "I2C_SCL": (22, "io"), "BUZZER": (19, "out"),
 },
}
bad = 0
for name, pins in boards.items():
    used = {}
    for sig, (g, d) in pins.items():
        probs = []
        if g not in VALID: probs.append("not a usable GPIO")
        if g in used: probs.append(f"duplicate of {used[g]}")
        if g in FLASH: probs.append("flash pin")
        if g in STRAP: probs.append("strapping pin")
        if g in PSRAM_WROVER: probs.append("PSRAM pin on WROVER modules")
        if g in INPUT_ONLY and d != "in": probs.append("input-only pin used as output")
        used[g] = sig
        if probs:
            bad += 1
        print(f"{name:36s} {sig:9s} GPIO{g:<3d} {d:3s} {'OK' if not probs else 'PROBLEM: ' + '; '.join(probs)}")
    print()
print("problems:", bad)
raise SystemExit(1 if bad else 0)
