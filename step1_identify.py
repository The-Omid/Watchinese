#!/usr/bin/env python3
"""Step 1 - scan, enumerate GATT, fingerprint the chipset.

Usage:
    python step1_identify.py                 # interactive scan + pick
    python step1_identify.py --name arrow    # filter by advertised name
    python step1_identify.py --address AA:BB:CC:DD:EE:FF
"""

from arrowwatch.scanner import main

if __name__ == "__main__":
    raise SystemExit(main())