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


if __name__ == '__main__':
    unittest.main()
