import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import ec

from scripts import keygen


class KeygenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.script = Path(shutil.copy(keygen.__file__, folder.name))
        self.output = self.script.parent / "output"

    def generate(self, *args):
        return subprocess.run(
            [sys.executable, self.script, *args], capture_output=True, text=True
        )

    def test_exports_agree_and_logs_contain_no_keys(self):
        result = self.generate("-p", "demo", "-y", "public", "-v")
        self.assertEqual(result.returncode, 0, result.stderr)
        public = (self.output / "demo_keyfile").read_bytes()
        self.assertEqual((public[0], len(public)), (1, 29))
        (device,) = json.loads((self.output / "demo_devices.json").read_bytes())
        self.assertEqual(device["name"], "demo")
        self.assertEqual(device["additionalKeys"], [])
        private = base64.b64decode(device["privateKey"], validate=True)
        pair = ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP224R1())
        self.assertEqual(
            pair.public_key().public_numbers().x.to_bytes(28, "big"), public[1:]
        )
        record = (self.output / "demo.keys").read_text()
        for data in (private, public[1:], hashlib.sha256(public[1:]).digest()):
            value = base64.b64encode(data).decode()
            self.assertIn(value, record)
            self.assertNotIn(value, result.stdout + result.stderr)
        self.assertIn(
            base64.b64encode(public[1:]),
            (self.output / "demo_public.yaml").read_bytes(),
        )
        if os.name == "posix":
            for path in self.output.iterdir():
                self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_new_prefix_preserves_previous_files(self):
        self.assertEqual(self.generate("-p", "first").returncode, 0)
        original = {p: p.read_bytes() for p in self.output.iterdir()}
        self.assertEqual(self.generate("-p", "second").returncode, 0)
        self.assertNotEqual(self.generate("-p", "first").returncode, 0)
        for path, data in original.items():
            self.assertEqual(path.read_bytes(), data)

    def test_collision_rolls_back_only_new_files(self):
        self.output.mkdir()
        old = self.output / "demo_keyfile"
        old.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            keygen.save_files(
                self.output, keygen.generate_files("demo", 1, "opt", False)
            )
        self.assertEqual(list(self.output.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b"keep")

    def test_unsafe_names_and_counts_fail_before_writing(self):
        for args in (("-p", "../bad"), ("-y", "x/y"), ("-n", "0"), ("-n", "2")):
            with self.subTest(args=args):
                self.assertNotEqual(self.generate(*args).returncode, 0)
                self.assertFalse(self.output.exists())
