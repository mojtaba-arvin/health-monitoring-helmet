from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "crates" / "helmet-py" / "python"
sys.path.insert(0, str(PACKAGE))

from helmet_py import decode_frame, encode_frame  # noqa: E402

KEY = bytes(range(32))
PAYLOAD = bytes.fromhex("a2000101a100187b")
# Independently generated with Python cryptography 46.0.4; CRC-32C is a separate reference implementation.
GOLDEN = bytes.fromhex(
    "010001000102030405060708000000010000000000000001"
    "00000000075bcd1500080000430ae40e5ed46f7f"
    "42d23a1b664c480cb42fa8e8f53b12a85dd43ebc"
)


class ProtocolCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["cargo", "build", "--locked", "-p", "helmet-py"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

    def test_codec_golden_vectors(self) -> None:
        frame = encode_frame(KEY, 0x0102030405060708, 1, 1, 123456789, PAYLOAD)
        self.assertEqual(frame, GOLDEN)
        decoded = decode_frame(KEY, GOLDEN)
        self.assertEqual(decoded.device_id, 0x0102030405060708)
        self.assertEqual(decoded.key_epoch, 1)
        self.assertEqual(decoded.sequence, 1)
        self.assertEqual(decoded.monotonic_timestamp_us, 123456789)
        self.assertEqual(decoded.message_type, 1)
        self.assertEqual(decoded.payload, PAYLOAD)

    def test_malformed_frames(self) -> None:
        with self.assertRaises(ValueError):
            decode_frame(KEY, GOLDEN[:-1])
        corrupted = bytearray(GOLDEN)
        corrupted[10] ^= 1
        with self.assertRaises(ValueError):
            decode_frame(KEY, bytes(corrupted))
        wrong_key = bytes([KEY[0] ^ 0xFF]) + KEY[1:]
        with self.assertRaises(ValueError):
            decode_frame(wrong_key, GOLDEN)

    def test_python_api_rejects_invalid_fields(self) -> None:
        with self.assertRaises(ValueError):
            encode_frame(b"short", 1, 1, 1, 1, PAYLOAD)
        with self.assertRaises(ValueError):
            encode_frame(KEY, 0, 1, 1, 1, PAYLOAD)
        with self.assertRaises(ValueError):
            encode_frame(KEY, 1, 0, 1, 1, PAYLOAD)
        with self.assertRaises(ValueError):
            encode_frame(KEY, 1, 1, 0, 1, PAYLOAD)
        with self.assertRaises(ValueError):
            encode_frame(KEY, 1, 1, 1, 1, b"")
        with self.assertRaises(ValueError):
            decode_frame(KEY, b"x" * 513)

    def test_rust_python_codec_parity(self) -> None:
        binary = ROOT / "target" / "debug" / "helmet-py"
        direct = subprocess.run(
            [str(binary)],
            input=(
                f"encode {KEY.hex()} 72623859790382856 1 1 123456789 {PAYLOAD.hex()}\n"
            ),
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(direct.stdout.strip(), f"ok:{GOLDEN.hex()}")
        self.assertEqual(
            encode_frame(KEY, 0x0102030405060708, 1, 1, 123456789, PAYLOAD),
            GOLDEN,
        )


if __name__ == "__main__":
    unittest.main()
