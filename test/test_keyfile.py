import base64
import unittest

from scripts import keygen, keywriter

KEY = bytes(range(28))
IMAGE = bytes([1]) + KEY


class KeyfileTests(unittest.TestCase):
    def test_generated_image_round_trips(self):
        data = keygen.generate_files("demo", 1, None, False)["demo_keyfile"]
        self.assertEqual(keywriter.parse_keyfile(data), data)

    def test_formats_agree(self):
        text = base64.b64encode(KEY)
        self.assertEqual(keywriter.parse_keyfile(IMAGE), IMAGE)
        self.assertEqual(keywriter.parse_keyfile(KEY, "raw"), IMAGE)
        self.assertEqual(keywriter.parse_keyfile(b"\r\n" + text + b"\r\n"), IMAGE)

    def test_ascii_length_collision_does_not_change_key_count(self):
        # 'A' = 65. This is 44 text keys in exactly 1 + 65 * 28 bytes.
        text = (base64.b64encode(KEY) + b"\n") * 44 + b" " * 17
        self.assertEqual(len(text), 1 + text[0] * 28)
        self.assertEqual(keywriter.parse_keyfile(text), bytes([44]) + 44 * KEY)

    def test_rejects_invalid_or_truncated_input(self):
        text = base64.b64encode(KEY)
        for bad in (
            b"",
            b"\0",
            bytes([2]) + KEY,
            IMAGE[:-1],
            IMAGE + b"x",
            bytes([1]) + bytes(28),
            bytes([1]) + b"\xff" * 28,
            text + b"\n!",
            text + b"\n" + base64.b64encode(KEY[:-1]),
            text + b"\n" + text + b"=",
            text[:-1],
            text + b"\nPrivate key: test",
        ):
            with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                keywriter.parse_keyfile(bad)

    def test_raw_is_opt_in_and_must_fit_in_full(self):
        self.assertEqual(keywriter.MAX_KEYS, 146)
        self.assertEqual(keywriter.parse_keyfile(KEY * 146, "raw")[0], 146)
        for data in (KEY * 147, KEY[:-1], KEY + b"\0"):
            with self.assertRaises(ValueError):
                keywriter.parse_keyfile(data, "raw")
        with self.assertRaises(ValueError):
            keywriter.parse_keyfile(KEY)
