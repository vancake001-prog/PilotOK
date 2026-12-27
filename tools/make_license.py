# -*- coding: utf-8 -*-
"""Генератор кодов активации PilotOK (только для владельца @back1ln).

Запуск в папке проекта:
    python tools/make_license.py 30      → код на 30 дней
    python tools/make_license.py 7 5     → 5 кодов на 7 дней
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.license import make_code


def main():
    if len(sys.argv) < 2:
        print("Использование: python tools/make_license.py <дней> [сколько кодов]")
        return
    days = int(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    print(f"Коды на {days} дн.:")
    for _ in range(count):
        print("  " + make_code(days))


if __name__ == "__main__":
    main()
