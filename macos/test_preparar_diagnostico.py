from pathlib import Path
import plistlib
import tempfile
import unittest

from preparar_diagnostico import ALLOW, debug_entitlements, source_app


class DebugEntitlementTests(unittest.TestCase):
    def test_retains_existing_entitlements(self):
        original = {'com.apple.security.device.audio-input': True,
                    'com.apple.security.cs.disable-library-validation': True,
                    'other': 'preserved'}
        expected = dict(original, **{ALLOW: True})
        self.assertEqual(plistlib.loads(debug_entitlements(plistlib.dumps(original))), expected)

    def test_rejects_non_dictionary(self):
        with self.assertRaisesRegex(ValueError, 'Entitlements'):
            debug_entitlements(plistlib.dumps(['invalid']))


class SourceAppTests(unittest.TestCase):
    def test_prefers_first_installed_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            complete, stems, plain = (Path(folder) / name for name in ('completo.app', 'stems.app', 'rev1.app'))
            with self.assertRaisesRegex(FileNotFoundError, 'Nenhuma copia REV1'):
                source_app((complete, stems, plain))
            plain.mkdir()
            self.assertEqual(source_app((complete, stems, plain)), plain)
            stems.mkdir()
            self.assertEqual(source_app((complete, stems, plain)), stems)
            complete.mkdir()
            self.assertEqual(source_app((complete, stems, plain)), complete)


if __name__ == '__main__':
    unittest.main()
