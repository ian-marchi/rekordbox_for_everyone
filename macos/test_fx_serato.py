import subprocess
import shutil
import tempfile
import unittest
from pathlib import Path

import diagnostico
import fx_serato


class ComposeTests(unittest.TestCase):
    def test_script_has_state_machine_logic_and_adapter_in_order(self):
        source = fx_serato.compose_script()
        positions = [source.index(marker) for marker in (
            'function createRev1FxCueState', 'function createMacFxProfile', 'FX: adaptador estilo Serato carregado')]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('correcao-led-experimental-ativa', source)
        self.assertIn('correcao-led-experimental-ativa', fx_serato.compose_script(led_stems=True))

    @unittest.skipUnless(shutil.which('node'), 'node indisponivel')
    def test_composed_script_is_valid_javascript(self):
        for led_stems in (False, True):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'composto.js'
                path.write_text(fx_serato.compose_script(led_stems), encoding='utf-8')
                subprocess.run(['node', '--check', str(path)], check=True)

    def test_messages_are_readable(self):
        self.assertEqual(fx_serato.describe({'type': 'send', 'payload': 'FX lado 1'}), 'FX lado 1')
        self.assertEqual(fx_serato.describe({'type': 'error', 'description': 'ReferenceError: x'}),
                         'ERRO no adaptador: ReferenceError: x')

    def test_copy_choices_point_to_the_installed_apps(self):
        self.assertEqual({name: target().name for name, target in fx_serato.COPIES.items()}, {
            'diagnostico': 'rekordbox REV1 Diagnostico 6.8.5.app',
            'completo': 'rekordbox REV1 Completo 6.8.5.app',
            'stems': 'rekordbox REV1 Stems 6.8.5.app',
            'rev1': 'rekordbox REV1 6.8.5.app'})

    def test_refuses_to_run_outside_macos(self):
        with self.assertRaisesRegex(RuntimeError, 'Execute no Mac'):
            fx_serato.main([])


class ProcessListTests(unittest.TestCase):
    def test_keeps_only_rekordbox_executables(self):
        listing = (
            '  412 /usr/libexec/logd\n'
            ' 7001 /Applications/rekordbox 6/rekordbox.app/Contents/MacOS/rekordbox\n'
            ' 7010 /Users/x/Applications/rekordbox REV1 Completo 6.8.5.app/Contents/MacOS/'
            'rekordboxAgent.app/Contents/MacOS/rekordboxAgent\n'
            ' 7011 /Users/x/a.app/Contents/Frameworks/rekordboxAgent Helper (GPU).app/Contents/MacOS/'
            'rekordboxAgent Helper (GPU)\n'
            ' 7100 /Users/x/rekordbox_for_everyone/macos/.venv/bin/python\n'
            ' 7200 rekordbox\n')
        self.assertEqual([pid for pid, _ in diagnostico.rekordbox_processes(listing)], [7001, 7010, 7011, 7200])
        self.assertEqual(diagnostico.rekordbox_processes(''), [])


if __name__ == '__main__':
    unittest.main()
