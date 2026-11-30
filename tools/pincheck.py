from pathlib import Path
import re

FLASH = set(range(6, 12))
STRAP = {0, 2, 5, 12, 15}
INPUT_ONLY = set(range(34, 40))
PSRAM_WROVER = {16, 17}
VALID = set(range(0, 40)) - {20, 24, 28, 29, 30, 31}

EXPECTED_CONFIG_PINS = {
    "PIN_BUTTON": ("BTN", 27),
    "PIN_I2S_BCK": ("I2S_BCLK", 14),
    "PIN_I2S_WS": ("I2S_WS", 13),
    "PIN_MIC_SD": ("MIC_DIN", 33),
    "PIN_AMP_DIN": ("SPK_DOUT", 32),
    "PIN_SDA": ("I2C_SDA", 21),
    "PIN_SCL": ("I2C_SCL", 22),
    "PIN_BUZZER": ("BUZZER", 19),
}

boards = {
    "Charm (classic ESP32 DevKit)": {
        "BTN": (27, "in"),
        "I2S_BCLK": (14, "out"),
        "I2S_WS": (13, "out"),
        "MIC_DIN": (33, "in"),
        "SPK_DOUT": (32, "out"),
        "I2C_SDA": (21, "io"),
        "I2C_SCL": (22, "io"),
        "BUZZER": (19, "out"),
    },
}


def check_config_header() -> int:
    root = Path(__file__).resolve().parent.parent
    cfg = root / "firmware" / "charm" / "config.example.h"
    if not cfg.is_file():
        print(f"config check: PROBLEM: missing {cfg}")
        return 1
    text = cfg.read_text(encoding="utf-8")
    defines = {
        m.group(1): int(m.group(2))
        for m in re.finditer(r"^\s*#define\s+(PIN_\w+)\s+(\d+)\b", text, re.M)
    }
    errors = 0
    for macro, (sig, expected_gpio) in EXPECTED_CONFIG_PINS.items():
        actual = defines.get(macro)
        if actual != expected_gpio:
            print(f"config.example.h {macro:12s} ({sig:8s}) PROBLEM: expected GPIO{expected_gpio}, got {actual}")
            errors += 1
    return errors


bad = 0
for name, pins in boards.items():
    used = {}
    for sig, (g, d) in pins.items():
        probs = []
        if g not in VALID:
            probs.append("not a usable GPIO")
        if g in used:
            probs.append(f"duplicate of {used[g]}")
        if g in FLASH:
            probs.append("flash pin")
        if g in STRAP:
            probs.append("strapping pin")
        if g in PSRAM_WROVER:
            probs.append("PSRAM pin on WROVER modules")
        if g in INPUT_ONLY and d != "in":
            probs.append("input-only pin used as output")
        used[g] = sig
        if probs:
            bad += 1
        print(f"{name:36s} {sig:9s} GPIO{g:<3d} {d:3s} {'OK' if not probs else 'PROBLEM: ' + '; '.join(probs)}")
    print()

bad += check_config_header()
print("problems:", bad)
raise SystemExit(1 if bad else 0)
