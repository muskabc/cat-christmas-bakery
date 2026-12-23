#!/usr/bin/env python3
"""Write the Christmas-bakery cat picture to the output directory.

The artwork ships beside this script as ``entry.png``.  Running this
module copies it, byte for byte, to ``/output/entry.png`` (an
``ENTRY_OUTPUT_DIR`` environment variable may point elsewhere, which is
handy for local testing; the default is what the sandbox expects).

Only the Python standard library is used and no network access happens.
"""

from __future__ import annotations

import os
import struct
import sys
import tempfile
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_WIDTH = 1024
EXPECTED_HEIGHT = 1024
MAX_BYTES = 1024 * 1024  # strictly under 1 MiB


def load_and_validate(source: Path) -> bytes:
    """Return the PNG bytes, failing loudly if they are not as expected."""
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise SystemExit(f"error: cannot read bundled image {source}: {exc}") from exc

    if not data.startswith(PNG_SIGNATURE):
        raise SystemExit("error: bundled image is not a PNG (bad signature)")
    if len(data) >= MAX_BYTES:
        raise SystemExit(
            f"error: bundled image is {len(data)} bytes, must be under {MAX_BYTES}"
        )
    # The first chunk after the signature must be IHDR: 4-byte length,
    # 4-byte type, then width and height as big-endian uint32 values.
    if len(data) < 24 or data[12:16] != b"IHDR":
        raise SystemExit("error: bundled PNG has no IHDR chunk")
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        raise SystemExit(
            f"error: bundled PNG is {width}x{height}, "
            f"expected {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
        )
    return data


def write_output(data: bytes, destination: Path) -> None:
    """Write *data* to *destination* as atomically as the fs allows."""
    out_dir = destination.parent
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        # The directory may already exist but not be owned by us; if it
        # is there, carrying on and letting the write speak for itself
        # is better than failing on the mkdir.
        if not out_dir.is_dir():
            raise

    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(out_dir), prefix=".entry-", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass  # permissions are best-effort in odd sandboxes
        os.replace(tmp_path, destination)
        tmp_path = None
    except OSError:
        # Fall back to a direct write if the temp-file dance is not
        # permitted (for example a pre-created, foreign-owned /output).
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass
        with open(destination, "wb") as handle:
            handle.write(data)

    try:
        os.chmod(destination, 0o644)
    except OSError:
        pass


def main() -> int:
    script_dir = Path(__file__).resolve().parent
    data = load_and_validate(script_dir / "entry.png")
    out_dir = Path(os.environ.get("ENTRY_OUTPUT_DIR") or "/output")
    destination = out_dir / "entry.png"
    write_output(data, destination)
    print(f"wrote {destination} ({len(data)} bytes, "
          f"{EXPECTED_WIDTH}x{EXPECTED_HEIGHT} PNG)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
