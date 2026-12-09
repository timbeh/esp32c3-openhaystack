import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from scripts import keywriter

IMAGE = b"\x01" + bytes(range(28))
ENTRY = bytes.fromhex("aa500104 00003100 00100000 6b657900") + bytes(16)


def table(entries=ENTRY):
    checksum = hashlib.md5(entries, usedforsecurity=False).digest()
    return (entries + b"\xeb\xeb" + b"\xff" * 14 + checksum).ljust(3072, b"\xff")


class WriterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.path = root / "input" / "demo_keyfile"
        self.path.parent.mkdir()
        self.path.write_bytes(IMAGE)
        self.archive = root / "deployed" / self.path.name
        self.enterContext(patch.object(keywriter, "SCRIPT_DIR", root))
        self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.ports = self.enterContext(patch.object(keywriter, "select_port"))
        self.tool = self.enterContext(patch.object(keywriter, "esptool", autospec=True))
        self.tool.FatalError = RuntimeError
        self.chip = self.tool.detect_chip.return_value.__enter__.return_value
        self.chip.CHIP_NAME = "ESP32-C3"
        self.tool.read_flash.side_effect = [table(), IMAGE]

    def test_dry_run_validates_before_port_selection(self):
        keywriter.main(["--dry-run"])
        self.path.write_bytes(IMAGE[:-1])
        with self.assertRaises(SystemExit):
            keywriter.main([])
        self.ports.assert_not_called()
        self.tool.detect_chip.assert_not_called()
        self.assertFalse(self.archive.exists())

    def test_explicit_file_stays_in_place(self):
        keywriter.main(["-p", "TEST", "-k", str(self.path)])
        self.tool.detect_chip.assert_called_once_with(port="TEST")
        esp = self.tool.run_stub.return_value
        self.tool.write_flash.assert_called_once_with(esp, [(0x310000, IMAGE)])
        self.assertEqual(
            self.tool.read_flash.call_args_list,
            [call(esp, 0x8000, 3072), call(esp, 0x310000, len(IMAGE))],
        )
        self.tool.reset_chip.assert_called_once_with(esp)
        self.assertTrue(self.path.exists())

    def test_queue_moves_only_after_verified_write(self):
        keywriter.main([])
        self.assertEqual(self.archive.read_bytes(), IMAGE)
        self.assertFalse(self.path.exists())

    def test_mismatch_or_flash_failure_preserves_input(self):
        for failure in (bytes(29), RuntimeError("read failed")):
            self.tool.read_flash.side_effect = [table(), failure]
            with self.assertRaises(SystemExit):
                keywriter.main([])
            self.assertEqual(self.path.read_bytes(), IMAGE)
            self.assertFalse(self.archive.exists())

    def test_existing_archive_blocks_write(self):
        self.archive.parent.mkdir()
        self.archive.write_bytes(b"keep")
        with self.assertRaises(SystemExit):
            keywriter.main([])
        self.tool.detect_chip.assert_not_called()
        self.assertEqual(self.archive.read_bytes(), b"keep")

    def test_replaced_input_is_left_for_the_next_deployment(self):
        replacement = IMAGE[:-1] + b"X"
        self.tool.reset_chip.side_effect = lambda esp: self.path.write_bytes(
            replacement
        )
        with self.assertRaisesRegex(SystemExit, "Queued input changed"):
            keywriter.main([])
        self.assertEqual(self.path.read_bytes(), replacement)
        self.assertFalse(self.archive.exists())

    def test_failed_write_keeps_the_original_input(self):
        self.tool.write_flash.side_effect = RuntimeError("connection lost")
        with self.assertRaisesRegex(SystemExit, "connection lost"):
            keywriter.main([])
        self.assertEqual(self.path.read_bytes(), IMAGE)
        self.assertFalse(self.archive.exists())
        self.tool.reset_chip.assert_not_called()

    def test_private_exports_and_oversized_files_never_reach_the_port(self):
        for name in ("demo.keys", "demo_devices.json"):
            path = self.path.with_name(name)
            path.write_bytes(IMAGE)
            with self.assertRaisesRegex(SystemExit, "Private exports"):
                keywriter.main(["-k", str(path)])
        self.path.write_bytes(b" " * 20000)
        with self.assertRaisesRegex(SystemExit, "too large"):
            keywriter.main([])
        self.tool.detect_chip.assert_not_called()

    def test_wrong_chip_never_writes(self):
        self.chip.CHIP_NAME = "ESP32"
        with self.assertRaises(SystemExit):
            keywriter.main([])
        self.tool.write_flash.assert_not_called()

    def test_wrong_layout_never_writes(self):
        wrong = ENTRY.replace(b"key", b"nvs")
        corrupt = table()[:48] + bytes(16)
        for bad in (b"", corrupt, table(wrong), table(ENTRY * 2), table(ENTRY + wrong)):
            self.tool.read_flash.side_effect = [bad]
            with self.assertRaises(SystemExit):
                keywriter.main([])
        self.tool.write_flash.assert_not_called()
