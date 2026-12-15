import hashlib
import csv
import io
from pathlib import Path
import unittest
from unittest.mock import patch

import install


class BinaryPatchTests(unittest.TestCase):
    def fixture(self):
        original = bytearray(128)
        original[10:19] = b'DDJ-FLX4\0'
        original[30:41] = install.GETTER_PREFIX
        original[60:71] = install.GETTER_PREFIX
        expected = bytearray(original)
        expected[10:18] = b'DDJ-REV1'
        expected[35] = expected[65] = 0x3f
        return bytes(original), bytes(expected)

    def test_only_expected_name_and_pid_bytes_change(self):
        original, expected = self.fixture()
        with patch.multiple(install, NAME_OFFSET=10, PID_OFFSETS=(35, 65),
                            ORIGINAL_SHA256=hashlib.sha256(original).hexdigest(),
                            PATCHED_SHA256=hashlib.sha256(expected).hexdigest()):
            self.assertEqual(install.patch_binary(original), expected)

    def test_mismatched_build_is_rejected(self):
        original, expected = self.fixture()
        with patch.multiple(install, NAME_OFFSET=10, PID_OFFSETS=(35, 65),
                            ORIGINAL_SHA256=hashlib.sha256(original).hexdigest(),
                            PATCHED_SHA256=hashlib.sha256(expected).hexdigest()):
            changed = bytearray(original)
            changed[-1] = 1
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                install.patch_binary(bytes(changed))

    def test_getter_bytes_checked_even_with_matching_digest(self):
        original, expected = self.fixture()
        changed = bytearray(original)
        changed[35] = 0x44
        with patch.multiple(install, NAME_OFFSET=10, PID_OFFSETS=(35, 65),
                            ORIGINAL_SHA256=hashlib.sha256(changed).hexdigest(),
                            PATCHED_SHA256=hashlib.sha256(expected).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'PID'):
                install.patch_binary(bytes(changed))

    def test_repository_mapping_has_expected_identity(self):
        self.assertTrue(install.mapping_data().startswith(b'@file,1,DDJ-REV1'))

    def test_stems_replace_only_sampler_pad_layer(self):
        original = list(csv.reader(io.StringIO(install.mapping_data().decode('utf-8'))))
        modified = list(csv.reader(io.StringIO(install.mapping_data(stems=True).decode('utf-8'))))
        stem_rows = [row for row in modified if len(row) > 1 and row[1] in
                     {'PAD1_PadMode4', 'PAD2_PadMode4', 'PAD3_PadMode4'}]
        self.assertEqual([(row[0], row[1], row[3], row[8]) for row in stem_rows], [
            ('ActivePartDrums', 'PAD1_PadMode4', '9030', '9030'),
            ('ActivePartVocal', 'PAD2_PadMode4', '9031', '9031'),
            ('ActivePartInst', 'PAD3_PadMode4', '9032', '9032'),
        ])
        preserved = [row for row in original if len(row) < 2 or not (
            row[0].startswith(tuple(f'PAD{i}_Sampler' for i in range(1, 9)))
            and '_PadMode4' in row[1])]
        self.assertEqual([row for row in modified if row not in stem_rows], preserved)

    def test_rejects_incomplete_sampler_mapping(self):
        broken = install.mapping_data().replace(b'PAD8_Sampler,PAD8_PadMode4', b'Changed,PAD8_PadMode4')
        with self.assertRaisesRegex(ValueError, 'sampler'):
            install.stems_mapping(broken)

    def test_stems_profile_keeps_four_deck_jog_mappings(self):
        rows = list(csv.reader(io.StringIO(install.mapping_data(stems=True).decode('utf-8'))))
        jogs = {row[0]: row for row in rows if row and row[0] in
                {'JogScratch', 'JogPitchBend', 'JogSearch', 'JogTouch',
                 'WheelPitchBend', 'WheelSearch'}}
        self.assertEqual(set(jogs), {'JogScratch', 'JogPitchBend', 'JogSearch',
                                    'JogTouch', 'WheelPitchBend', 'WheelSearch'})
        for row in jogs.values():
            self.assertEqual(row[4:8], ['0', '1', '2', '3'])


    def known(self, *extra):
        names = ['Sampler', '4BeatLoop'] + [f'PAD{n}_Sampler' for n in range(1, 5)] + list(extra)
        xml = ''.join(f'<COMMAND displayname = "x" csvname = "{name}" type = "1"/>\n' for name in names)
        return install.known_functions(b'\0lixo' + xml.encode() + b'\0')

    def test_complete_profile_changes_only_the_function_and_comment(self):
        original = install.mapping_data()
        everything = self.known('AutoLoop', 'Stems', 'ActivePartDrums', 'ActivePartVocal',
                                'ActivePartInst', 'ActivePartBass')
        result, applied, skipped = install.complete_mapping(original, everything)
        self.assertEqual((len(applied), skipped), (6, []))
        before, after = original.splitlines(keepends=True), result.splitlines(keepends=True)
        self.assertEqual(len(before), len(after))
        changed = {a.split(b',')[1]: (b, a) for b, a in zip(before, after) if a != b}
        self.assertEqual(set(changed), set(install.COMPLETE_REMAPS))
        for control, (old, new) in changed.items():
            self.assertEqual(new.split(b',')[0], install.COMPLETE_REMAPS[control][1])
            self.assertEqual(new.split(b',')[1:14], old.split(b',')[1:14])      # codigos MIDI intactos
            self.assertEqual(new[-2:], old[-2:])                                # fim de linha preservado
        self.assertIn(b'AutoLoop,4BeatLoop,Button,9014,0,1,2,3,9014,0,1,2,3,Fast,Auto Loop On/Off', result)
        self.assertIn(b'Stems,SamplerMode,Button,9022,0,1,2,3,9022,0,1,2,3,Fast,STEMS Mode On/Off', result)
        self.assertIn(b'PAD5_Sampler,PAD5_PadMode4,Pad,9034', result)           # demais pads continuam no sampler
        self.assertIn(b'PAD1_Sampler+Shift,PAD1_PadMode4+Shift', result)
        # O instalador parte sempre do mapeamento original verificado; um ja convertido e recusado.
        with self.assertRaisesRegex(ValueError, 'nao correspondem'):
            install.complete_mapping(result, everything)

    def test_complete_profile_skips_functions_this_build_lacks(self):
        original = install.mapping_data()
        result, applied, skipped = install.complete_mapping(
            original, self.known('AutoLoop', 'ActivePartDrums', 'ActivePartVocal', 'ActivePartInst'))
        self.assertEqual(len(applied), 4)
        self.assertEqual([text.split(' (')[1] for text in skipped],
                         ['funcao Stems ausente neste rekordbox)', 'funcao ActivePartBass ausente neste rekordbox)'])
        self.assertIn(b'Sampler,SamplerMode,Button,9022', result)
        self.assertIn(b'PAD4_Sampler,PAD4_PadMode4,Pad,9033', result)
        self.assertIn(b'ActivePartInst,PAD3_PadMode4,Pad,9032', result)

    def test_complete_profile_refuses_when_function_list_is_unreadable(self):
        with self.assertRaisesRegex(ValueError, 'lista de funcoes'):
            install.complete_mapping(install.mapping_data(), install.known_functions(b'sem xml'))
        broken = install.mapping_data().replace(b'Sampler,SamplerMode', b'Outro,OutroControle')
        with self.assertRaisesRegex(ValueError, 'nao correspondem'):
            install.complete_mapping(broken, self.known('AutoLoop', 'Stems'))


class IntegratedProfileTests(unittest.TestCase):
    """Perfil integrado: mapeamento, script do agente, Frida Gadget e executavel."""

    def known(self, *without):
        names = {b'MasterCue', b'Sync', b'Master'} | set(install.AGENT_NAMES)
        return names - set(without)

    def rows(self, data):
        return [line.split(b',') for line in data.splitlines()]

    def test_adds_only_what_the_agent_needs(self):
        original = install.mapping_data()
        result, config, applied, skipped = install.agent_mapping(original, self.known())
        self.assertEqual((config, skipped), ({'sync': True, 'beats': True}, []))
        self.assertEqual(len(applied), 4)
        before, after = original.splitlines(keepends=True), result.splitlines(keepends=True)
        self.assertEqual(len(after), len(before) + 14)
        self.assertTrue(all(len(row) == 15 for row in self.rows(result)))
        self.assertTrue(all(line.endswith(b'\r\n') for line in after))
        added = [line for line in after if line not in before]
        removed = [line for line in before if line not in after]
        self.assertEqual(sorted(line.split(b',')[0] for line in removed), [b'#MasterCue', b'Master', b'TempoRange'])
        self.assertEqual([line for line in after if line in before], [line for line in before if line in after])
        new = {row[0]: row for row in self.rows(b''.join(added))}
        self.assertEqual(len(new), 17)
        for side, channel in ((1, b'94'), (2, b'95')):
            for slot in (1, 2, 3):
                row = new[b'FX%d-%dOnMomentary' % (side, slot)]
                self.assertEqual(row[1:9], [row[0], b'Button', channel + b'7%d' % (3 + slot), b'', b'', b'', b'', b''])
            for name, note in ((b'2BeatDown', b'7A'), (b'3BeatDown', b'7B'), (b'2BeatUp', b'7C'), (b'3BeatUp', b'7D')):
                self.assertEqual(new[b'FX%d-%s' % (side, name)][3], channel + note)
        self.assertEqual(new[b'MasterCue'][:9], [b'MasterCue', b'MasterCue', b'Button', b'9663', b'', b'', b'', b'', b'9663'])
        self.assertEqual(new[b'Master'][1:9], [b'Sync+LongPress', b'Button', b'9060', b'0', b'1', b'2', b'3', b''])
        self.assertEqual(new[b'TempoRange'][1:9], [b'Sync+Shift', b'Button', b'905C', b'0', b'1', b'2', b'3', b'905C'])
        # As linhas originais dos botoes FX, da alavanca e do Level/Depth continuam como estavam.
        for line in (b'FX1-1On,FX1-1On,Button,9470,,,,,9470', b'FX2Lever,FX2Lever,Button,9550',
                     b'FX1-1,FX1-1,KnobSliderHiRes,B402', b'Sync,Sync,Button,9058,0,1,2,3,9058'):
            self.assertIn(line, result)
        # Nenhum codigo de entrada novo repete um codigo que o mapeamento ja usava.
        used = set()
        for row in self.rows(original):
            used |= install.input_codes(row)
        self.assertFalse({row[3] for row in new.values() if row[0] not in (b'MasterCue', b'Master', b'TempoRange')} & used)

    def test_notes_match_the_agent(self):
        core = (install.HERE / 'rev1_agent_core.js').read_text(encoding='utf-8')
        self.assertIn('const FX_ENGINE = 0x74, DEAD_NOTE = 0x7f;', core)
        self.assertIn('control === 0x06 ? 0x7a : 0x7c', core)
        used = set()
        for row in self.rows(install.agent_mapping(install.mapping_data(), self.known())[0]):
            used |= install.input_codes(row)
        # A nota "morta" que o agente usa para descartar uma mensagem nao pode ter funcao.
        self.assertFalse({b'9%X7F' % channel for channel in range(6)} & used)
        self.assertEqual(install.input_codes(b'Sync,Sync,Button,9058,0,1,2,3,9058,0,1,2,3,,x'.split(b',')),
                         {b'9058', b'9158', b'9258', b'9358'})
        self.assertEqual(install.input_codes(b'P,PAD,Pad,9074,7,9,,,,,,,,,'.split(b',')), {b'9774', b'9974'})
        self.assertEqual(install.input_codes(b'ChannelLevel,ChannelLevel,Indicator,,,,,,B002,0,1,2,3,RO,x'.split(b',')), set())

    def test_optional_parts_follow_what_the_build_has(self):
        original = install.mapping_data()
        beats = [name for name in install.AGENT_NAMES if b'Beat' in name]
        result, config, applied, skipped = install.agent_mapping(original, self.known(beats[0], b'MasterCue'))
        self.assertEqual(config, {'sync': True, 'beats': False})
        self.assertEqual(len(skipped), 2)
        self.assertNotIn(b'947A', result)
        self.assertIn(b'#MasterCue,MasterCue,Button,9663', result)
        self.assertIn(b'FX1-1OnMomentary,FX1-1OnMomentary,Button,9474', result)
        with self.assertRaisesRegex(ValueError, 'OnMomentary'):
            install.agent_mapping(original, self.known(b'FX2-3OnMomentary'))

    def test_refuses_an_unexpected_or_already_converted_mapping(self):
        original = install.mapping_data()
        converted = install.agent_mapping(original, self.known())[0]
        with self.assertRaisesRegex(ValueError, 'ja esta em uso|nao encontrada'):
            install.agent_mapping(converted, self.known())
        with self.assertRaisesRegex(ValueError, 'SYNC'):
            install.agent_mapping(original.replace(b'Master,Sync+LongPress,Button,905C', b'Master,Sync+LongPress,Button,905D'),
                                  self.known())
        with self.assertRaisesRegex(ValueError, 'ja esta em uso'):
            install.agent_mapping(original.replace(b'FX1-1Select,FX1-1Select.Down,Button,9463',
                                                   b'FX1-1Select,FX1-1Select.Down,Button,9475'), self.known())
        with self.assertRaisesRegex(ValueError, 'formato'):
            install.agent_mapping(original + b'linha,curta\r\n', self.known())

    def test_stacks_on_the_complete_profile(self):
        known = install.known_functions(
            b''.join(b'csvname = "%s"\n' % name for name in
                     [b'Sampler', b'4BeatLoop', b'AutoLoop', b'PAD1_Sampler', b'PAD2_Sampler', b'PAD3_Sampler',
                      b'PAD4_Sampler', b'MasterCue', b'FX1-2BeatDown']))
        self.assertIn(b'FX1-2BeatDown', known)          # nomes com hifen fazem parte da lista
        complete, applied, _ = install.complete_mapping(install.mapping_data(), known)
        result = install.agent_mapping(complete, known | set(install.AGENT_NAMES))[0]
        self.assertIn(b'AutoLoop,4BeatLoop,Button,9014', result)
        self.assertIn(b'FX2-3OnMomentary,FX2-3OnMomentary,Button,9576', result)

    def test_object_names_are_whole_strings(self):
        binary = b'\0FX1-1OnMomentary\0CH1_FX1-2OnMomentary\0MasterCueDeviceComponent\0'
        self.assertEqual(install.object_names(binary, install.AGENT_NAMES), {b'FX1-1OnMomentary'})

    def test_agent_script_starts_with_the_configuration(self):
        script = install.agent_script({'sync': True, 'beats': False, 'masterBoostDb': 12.0, 'version': 'x'}).decode('utf-8')
        first, rest = script.split('\n', 1)
        self.assertEqual(first, 'globalThis.REV1_CONFIG = {"beats": false, "masterBoostDb": 12.0, "sync": true, "version": "x"};')
        positions = [rest.index(marker) for marker in ('root.createRev1FxCueState =', 'root.createRev1MacCore =',
                                                         "logger('agente REV1 iniciado'")]
        self.assertEqual(positions, sorted(positions))
        self.assertRegex(install.agent_version(), r'^agente [0-9a-f]{12}$')
        with patch.object(install, 'AGENT_SOURCES', (install.HERE / 'nao-existe.js',)):
            with self.assertRaisesRegex(FileNotFoundError, 'pasta inteira'):
                install.agent_script({})

    def test_gadget_configuration_points_to_the_agent(self):
        import json
        self.assertEqual(json.loads(install.gadget_config()),
                         {'interaction': {'type': 'script', 'path': 'rev1-agent.js', 'on_change': 'ignore'}})
        self.assertTrue(install.GADGET_URL.startswith('https://github.com/frida/frida/releases/download/16.5.9/'))
        self.assertEqual(install.GADGET_LOAD_PATH, '@executable_path/../' + '/'.join(install.GADGET_FOLDER[1:]) + '/FridaGadget.dylib')

    def test_master_boost_is_limited(self):
        self.assertEqual(install.master_boost_db(None), 12.0)
        self.assertEqual(install.master_boost_db(0), 0.0)
        self.assertEqual(install.master_boost_db(6.04), 6.0)
        for bad in (-1, 12.5, float('nan')):
            with self.assertRaisesRegex(ValueError, 'entre 0 e 12'):
                install.master_boost_db(bad)

    def test_gadget_archive_is_always_checked(self):
        import lzma
        import tempfile
        import test_macho
        intel = test_macho.image(test_macho.base_commands())
        archive = lzma.compress(intel)
        with tempfile.TemporaryDirectory() as folder:
            good, bad = Path(folder) / 'gadget.xz', Path(folder) / 'outro.xz'
            good.write_bytes(archive)
            bad.write_bytes(archive + b'x')
            with patch.multiple(install, GADGET_XZ_SHA256=hashlib.sha256(archive).hexdigest(),
                                GADGET_INTEL_SHA256=hashlib.sha256(intel).hexdigest(),
                                GADGET_CACHE=Path(folder) / 'cache' / 'gadget.xz'):
                self.assertEqual(install.gadget_library(install.gadget_archive(good)), intel)
                with self.assertRaisesRegex(ValueError, 'SHA-256 diferente'):
                    install.gadget_archive(bad)
                with self.assertRaisesRegex(FileNotFoundError, 'nao encontrado'):
                    install.gadget_archive(Path(folder) / 'falta.xz')
                with patch.object(install, 'gadget_candidates', lambda path=None: [Path(folder) / 'falta.xz']):
                    with self.assertRaisesRegex(RuntimeError, '--baixar-gadget'):
                        install.gadget_archive()
                with patch.object(install, 'GADGET_INTEL_SHA256', '0' * 64):
                    with self.assertRaisesRegex(ValueError, 'descompactado diferente'):
                        install.gadget_library(archive)

    def test_download_is_kept_only_when_the_hash_matches(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / 'cache' / 'gadget.xz'

            def fake_curl(payload):
                def run(command, check):
                    self.assertEqual(command[0], '/usr/bin/curl')
                    self.assertEqual(command[-1], install.GADGET_URL)
                    self.assertIn('=https', command)
                    Path(command[command.index('--output') + 1]).write_bytes(payload)
                return run

            with patch.multiple(install, GADGET_CACHE=cache, GADGET_XZ_SHA256=hashlib.sha256(b'certo').hexdigest()), \
                    patch.object(install, 'gadget_candidates', lambda path=None: [cache]):
                with patch.object(install.subprocess, 'run', fake_curl(b'errado')):
                    with self.assertRaisesRegex(ValueError, 'baixado nao corresponde'):
                        install.gadget_archive(download=True)
                self.assertEqual(list(cache.parent.iterdir()), [])
                with patch.object(install.subprocess, 'run', fake_curl(b'certo')):
                    self.assertEqual(install.gadget_archive(download=True), b'certo')
                self.assertEqual(cache.read_bytes(), b'certo')
                self.assertEqual(install.gadget_archive(), b'certo')        # da proxima vez nao baixa

    def test_agent_executable_adds_a_weak_load_and_checks_the_hash(self):
        import macho
        import test_macho
        patched = test_macho.image(test_macho.base_commands())
        expected = macho.add_load_dylib(patched, install.GADGET_LOAD_PATH, weak=True)
        with patch.object(install, 'AGENT_EXE_SHA256', hashlib.sha256(expected).hexdigest()):
            result = install.agent_executable(bytearray(patched))
            self.assertEqual(result, expected)
            self.assertEqual(macho.load_commands(result)[-1][0], macho.LC_LOAD_WEAK_DYLIB)
            self.assertEqual(macho.dylib_names(result)[-1], install.GADGET_LOAD_PATH)
        with self.assertRaisesRegex(ValueError, 'Hash do executavel com o agente'):
            install.agent_executable(patched)

    def test_entitlements_keep_the_original_ones(self):
        import plistlib
        raw = plistlib.dumps({'com.apple.security.device.audio-input': True,
                              'com.apple.security.cs.disable-library-validation': True})
        self.assertEqual(plistlib.loads(install.agent_entitlements(raw)),
                         {'com.apple.security.device.audio-input': True,
                          'com.apple.security.cs.disable-library-validation': True,
                          install.PAGE_PROTECTION: True})
        self.assertEqual(plistlib.loads(install.agent_entitlements(b'')), {install.PAGE_PROTECTION: True})
        with self.assertRaisesRegex(ValueError, 'inesperados'):
            install.agent_entitlements(plistlib.dumps(['lista']))

    def test_profiles_are_exclusive(self):
        for flags in (['--stems', '--integrado'], ['--completo', '--integrado'], ['--stems', '--completo']):
            with self.assertRaisesRegex(ValueError, 'somente um'):
                install.main(flags)


if __name__ == '__main__':
    unittest.main()
