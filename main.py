#!/usr/bin/env python3
"""Write the Christmas-bakery cat picture to the output directory.

The artwork ships beside this script as ``entry.png``.  Running this
module copies it, byte for byte, to ``/output/entry.png`` (an
``ENTRY_OUTPUT_DIR`` environment variable may point elsewhere, which is
handy for local testing; the default is what the sandbox expects).

Only the Python standard library is used and no network access happens.
"""

from __future__ import annotations

import binascii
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
    # Walk every chunk instead of trusting the header alone: a truncated
    # or corrupted file can carry a perfectly good IHDR while its image
    # data is missing, so each chunk's bounds and CRC get checked, the
    # image must contain pixel data, and IEND must end exactly at EOF.
    offset = len(PNG_SIGNATURE)
    seen: list[bytes] = []
    while offset < len(data):
        if offset + 8 > len(data):
            raise SystemExit("error: bundled PNG ends inside a chunk header")
        (payload_len,) = struct.unpack_from(">I", data, offset)
        kind = data[offset + 4 : offset + 8]
        if not kind.isalpha():
            raise SystemExit(f"error: bundled PNG has a non-letter chunk type {kind!r}")
        end = offset + 8 + payload_len
        if end + 4 > len(data):
            raise SystemExit(
                f"error: bundled PNG chunk {kind.decode('ascii')} overruns the file"
            )
        payload = data[offset + 8 : end]
        (stored_crc,) = struct.unpack_from(">I", data, end)
        if binascii.crc32(kind + payload) & 0xFFFFFFFF != stored_crc:
            raise SystemExit(
                f"error: bundled PNG chunk {kind.decode('ascii')} fails its CRC check"
            )
        if not seen and (kind != b"IHDR" or payload_len != 13):
            raise SystemExit("error: bundled PNG does not start with a 13-byte IHDR")
        seen.append(kind)
        offset = end + 4
        if kind == b"IEND":
            break
    if not seen or seen[-1] != b"IEND":
        raise SystemExit("error: bundled PNG has no terminating IEND chunk")
    if offset != len(data):
        raise SystemExit("error: bundled PNG has trailing bytes after IEND")
    if b"IDAT" not in seen:
        raise SystemExit("error: bundled PNG contains no IDAT image data")
    if seen.count(b"IHDR") != 1:
        raise SystemExit("error: bundled PNG must contain exactly one IHDR")
    width, height = struct.unpack_from(">II", data, len(PNG_SIGNATURE) + 8)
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

    # Read the result back so a short or torn write is reported here
    # rather than silently handing the sandbox a damaged picture, then
    # flush the directory entry on filesystems that support it.
    try:
        written = destination.read_bytes()
    except OSError as exc:
        raise SystemExit(f"error: cannot re-read {destination}: {exc}") from exc
    if written != data:
        raise SystemExit(
            f"error: {destination} holds {len(written)} bytes after writing, "
            f"expected {len(data)} identical bytes"
        )
    try:
        dir_fd = os.open(out_dir, os.O_RDONLY)
    except OSError:
        dir_fd = None
    if dir_fd is not None:
        try:
            os.fsync(dir_fd)
        except OSError:
            pass
        finally:
            os.close(dir_fd)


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
