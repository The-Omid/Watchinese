#!/usr/bin/env python3
"""Step 1 - scan, enumerate GATT, fingerprint the chipset.

Usage:
    python scripts/step1_identify.py                 # interactive scan + pick
    python scripts/step1_identify.py --name arrow    # filter by advertised name
    python scripts/step1_identify.py --address AA:BB:CC:DD:EE:FF
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch.scanner import main

if __name__ == "__main__":
    raise SystemExit(main())