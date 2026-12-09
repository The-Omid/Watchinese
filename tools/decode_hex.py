#!/usr/bin/env python3
"""Decode FitPro hex dumps from nRF Connect / Wireshark / a text file.

Accepts:
    python tools/decode_hex.py "cd 00 09 12 01 01 00 04 a5 83 73 db"
    python tools/decode_hex.py captures/nrf_connect_export.txt
    python tools/decode_hex.py --stdin < dump.txt

Every run of 8+ space/colon/dash separated hex byte pairs is treated as a
stream chunk and reassembled, so chunked notifications and glued frames are
handled. Lines that are not hex are ignored.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import fitpro, njy

TOKEN_SPLIT = re.compile(r"[^0-9A-Fa-f]+")


def _token_bytes(tok: str) -> list[int] | None:
    if len(tok) == 2:
        return [int(tok, 16)]
    if len(tok) >= 16 and len(tok) % 2 == 0:
        return list(bytes.fromhex(tok))
    return None


def extract_runs(line: str, min_bytes: int = 8) -> list[bytes]:
    """Return the longest run(s) of hex bytes on a line.

    Handles spaced bytes (`cd 00 11`), prefixed bytes (`0xCD,0x00`) and compact
    hex (`cd001115...`).
    """
    text = line.replace("0x", " ").replace("0X", " ")
    tokens = [t for t in TOKEN_SPLIT.split(text) if t]
    runs: list[bytes] = []
    current: list[int] = []
    for tok in tokens:
        values = _token_bytes(tok)
        if values is not None:
            current.extend(values)
        else:
            if len(current) >= min_bytes:
                runs.append(bytes(current))
            current = []
    if len(current) >= min_bytes:
        runs.append(bytes(current))
    if not runs:
        return []
    longest = max(len(r) for r in runs)
    return [r for r in runs if len(r) == longest]


def decode_stream(chunks: list[tuple[int | None, bytes]], as_json: bool,
                  protocol: str = "auto") -> int:
    if protocol == "auto":
        first = chunks[0][1] if chunks else b""
        protocol = "njy" if first[:1] == b"\xBC" else "fitpro"

    if protocol == "njy":
        assembler = njy.FrameAssembler()
        loop_frames = lambda chunk: ((f, njy.decode(f)) for f in assembler.feed(chunk))
    else:
        assembler = fitpro.FrameAssembler()
        loop_frames = lambda chunk: ((f, fitpro.decode_frame(f)) for f in assembler.feed(chunk))

    total = 0
    for lineno, chunk in chunks:
        for frame, decoded in loop_frames(chunk):
            total += 1
            if as_json:
                print(json.dumps({"line": lineno, "raw": frame.raw.hex(), **decoded}))
                continue
            prefix = f"[line {lineno}] " if lineno is not None else ""
            print(f"{prefix}{frame}")
            if decoded.get("type") in ("heart_rate", "device_info", "hardware", "notification",
                                       "battery", "firmware", "product_id", "spo2",
                                       "blood_pressure", "heart_rate_day", "spo2_day",
                                       "blood_pressure_day"):
                detail = {k: v for k, v in decoded.items()
                          if k not in ("type", "payload_hex", "command", "control")}
                print(f"    -> {decoded['type']}: {detail}")
    if assembler.buf:
        print(f"WARNING: {len(assembler.buf)} trailing byte(s) did not form a frame: "
              f"{bytes(assembler.buf).hex()}", file=sys.stderr)
    print(f"Decoded {total} frame(s) as {protocol}.", file=sys.stderr)
    return 0 if total else 3


def use_utf8_stdio() -> None:
    """Let custom UTF-8 notification text print on Windows cp1252 consoles."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    use_utf8_stdio()
    p = argparse.ArgumentParser(description="Decode FitPro protocol hex dumps.")
    p.add_argument("input", nargs="?", help="Hex string, or a text file containing hex.")
    p.add_argument("--stdin", action="store_true", help="Read text from stdin.")
    p.add_argument("--json", action="store_true", dest="as_json")
    p.add_argument("--protocol", choices=("auto", "fitpro", "njy"), default="auto",
                   help="Frame family (auto detects 0xCD vs 0xBC).")
    args = p.parse_args(argv)

    chunks: list[tuple[int | None, bytes]] = []
    if args.stdin or args.input in (None, "-"):
        for i, line in enumerate(sys.stdin, 1):
            for run in extract_runs(line):
                chunks.append((i, run))
    else:
        candidate = Path(args.input)
        if candidate.exists():
            for i, line in enumerate(candidate.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                for run in extract_runs(line):
                    chunks.append((i, run))
        else:
            for run in extract_runs(args.input):
                chunks.append((None, run))
    if not chunks:
        print("No hex byte runs of 8+ bytes found.", file=sys.stderr)
        return 2
    return decode_stream(chunks, args.as_json, args.protocol)


if __name__ == "__main__":
    raise SystemExit(main())