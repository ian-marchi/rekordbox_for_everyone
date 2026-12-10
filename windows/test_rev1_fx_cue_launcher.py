import threading
import unittest

import rev1_fx_cue_launcher as launcher
from rev1_fx_cue_launcher import prepare_mapping, remap_controls

# Linhas no formato do CSV de sistema e no formato regravado pelo rekordbox.
SYSTEM_ROWS = [
    '4BeatLoop,4BeatLoop,Button,9014,0,1,2,3,9014,0,1,2,3,Fast,4Beat Loop',
    'ActiveLoop,4BeatLoop+Shift,Button,9050,0,1,2,3,9050,0,1,2,3,,Loop Active/Non active',
    'Sync,Sync,Button,9058,0,1,2,3,9058,0,1,2,3,Blink=600,Sync On/Off',
    'Master,Sync+LongPress,Button,905C,0,1,2,3,,,,,,,Master On/Off',
    'TempoRange,Sync+Shift,Button,9060,0,1,2,3,9060,0,1,2,3,,Tempo Range',
    'Sampler,SamplerMode,Button,9022,0,1,2,3,9022,0,1,2,3,Fast,SAMPLER Mode On/Off',
    'KeyShift,Sampler+Shift,Button,906F,0,1,2,3,906F,0,1,2,3,Fast,KEY SHIFT Mode On/Off',
] + [f'PAD{n}_Sampler,PAD{n}_PadMode4,Pad,903{n - 1},7,9,11,13,903{n - 1},7,9,11,13,Fast,Sample Slot {n} play'
     for n in range(1, 9)] + [
    f'PAD{n}_Sampler+Shift,PAD{n}_PadMode4+Shift,Pad,903{n - 1},8,10,12,14,903{n - 1},8,10,12,14,Fast,Sample Slot {n} stop'
    for n in range(1, 9)]
PERSONAL_ROWS = [
    '4BeatLoop,4BeatLoop,Button,,9014,9114,9214,9314,,9014,9114,9214,9314,Fast;,4Beat Loop',
    'Master,Sync+LongPress,Button,,905C,915C,925C,935C,,,,,,,Master On/Off',
    'Sync,Sync,Button,,9058,9158,9258,9358,,9058,9158,9258,9358,Blink=600;,Sync On/Off',
    'TempoRange,Sync+Shift,Button,,9060,9160,9260,9360,,9060,9160,9260,9360,,Tempo Range',
    'Sampler,SamplerMode,Button,,9022,9122,9222,9322,,9022,9122,9222,9322,Fast;,SAMPLER Mode On/Off',
    'KeyShift,Sampler+Shift,Button,,906F,916F,926F,936F,,906F,916F,926F,936F,Fast;,KEY SHIFT Mode On/Off',
] + [f'PAD{n}_Sampler,PAD{n}_PadMode4,DdjSxPad,,973{n - 1},993{n - 1},9B3{n - 1},9D3{n - 1},,'
     f'973{n - 1},993{n - 1},9B3{n - 1},9D3{n - 1},Fast;,Sample Slot {n} play' for n in range(1, 9)]
STEMS = ['ActivePartDrums', 'ActivePartVocal', 'ActivePartInst', 'ActivePartBass']


def sample():
    result = ['@file,1,DDJ-REV1']
    for side, ch in ((1, '94'), (2, '95')):
        for slot in range(1, 4):
            name = f'FX{side}-{slot}On'
            result.append(f'{name},{name},Button,{ch}{0x6f + slot:02X},,,,,,,,,,,')
        for direction, note in (('Down', '06'), ('Up', '07')):
            name = f'FX{side}-1Beat{direction}'
            result.append(f'{name},{name},Button,{ch}{note},,,,,,,,,,,')
    return ('\r\n'.join(result) + '\r\n').encode()


class MappingTests(unittest.TestCase):
    def test_appends_mix_without_rewriting_existing_map(self):
        raw = sample()
        result, changed = prepare_mapping(raw)
        self.assertTrue(changed)
        self.assertTrue(result.startswith(raw))
        self.assertIn(b'HeadphonesMix,HeadphonesMix,KnobSliderHiRes,B60C', result)
        self.assertIn(b'MasterCue,MasterCue,Button,9663', result)
        for side, ch in ((1, '94'), (2, '95')):
            for slot, direction, code in ((2, 'Down', '7A'), (3, 'Down', '7B'),
                                          (2, 'Up', '7C'), (3, 'Up', '7D')):
                entry = f'FX{side}-{slot}Beat{direction},FX{side}-{slot}Beat{direction},Button,{ch}{code}'
                self.assertIn(entry.encode(), result)
        self.assertEqual(prepare_mapping(result), (result, False))

    def test_rejects_collision(self):
        raw = sample() + b'Other,Other,KnobSlider,B60C,,,,,,,,,,,\r\n'
        with self.assertRaisesRegex(ValueError, 'atribuido'):
            prepare_mapping(raw)

    def test_rejects_missing_effect(self):
        with self.assertRaisesRegex(ValueError, 'FX2-3On'):
            prepare_mapping(sample().replace(b'FX2-3On,FX2-3On', b'Other,Other'))

    def test_appends_master_without_duplicating_existing_mix(self):
        raw = sample() + b'HeadphonesMix,HeadphonesMix,KnobSliderHiRes,B60C,,,,,,,,,,,\r\n'
        result, changed = prepare_mapping(raw)
        self.assertTrue(changed)
        self.assertEqual(result.count(b'HeadphonesMix,HeadphonesMix'), 1)
        self.assertIn(b'MasterCue,MasterCue,Button,9663', result)

    def test_rejects_fx_group_code_collision(self):
        raw = sample() + b'Other,Other,Button,947A,,,,,,,,,,,\r\n'
        with self.assertRaisesRegex(ValueError, '947A'):
            prepare_mapping(raw)

    def test_rejects_missing_original_beat_control(self):
        raw = sample().replace(b'FX2-1BeatUp,FX2-1BeatUp', b'Other,Other')
        with self.assertRaisesRegex(ValueError, 'FX2-1BeatUp'):
            prepare_mapping(raw)


    def test_remaps_loop_stems_and_sync_in_both_formats(self):
        for rows in (SYSTEM_ROWS, PERSONAL_ROWS):
            text = '\r\n'.join(rows) + '\r\n'
            result, pending = remap_controls(text)
            self.assertEqual(pending, [])
            before, after = text.splitlines(), result.splitlines()
            self.assertEqual(len(before), len(after))
            changed = {a.split(',')[1]: (b, a) for b, a in zip(before, after) if a != b}
            self.assertEqual(set(changed), {'4BeatLoop', 'Sync+LongPress', 'Sync+Shift', 'SamplerMode'} |
                             {f'PAD{n}_PadMode4' for n in range(1, 5)})
            self.assertTrue(changed['4BeatLoop'][1].startswith('AutoLoop,4BeatLoop,Button,'))
            self.assertIn('9014', changed['4BeatLoop'][1])
            for n, function in enumerate(STEMS, 1):
                old, new = changed[f'PAD{n}_PadMode4']
                self.assertEqual(new.split(',')[0], function)
                # Somente a funcao e o comentario mudam; os codigos MIDI ficam iguais.
                self.assertEqual(new.split(',')[1:14], old.split(',')[1:14])
            old, new = changed['SamplerMode']
            self.assertEqual(new.split(',')[0], 'Stems')
            self.assertEqual(new.split(',')[1:14], old.split(',')[1:14])
            self.assertEqual(new.split(',')[14], 'STEMS Mode On/Off')
            master, tempo = changed['Sync+LongPress'][1], changed['Sync+Shift'][1]
            self.assertNotIn('5C', master)
            self.assertNotIn('60,', tempo)
            self.assertIn('9060', master)
            self.assertIn('905C', tempo)
            self.assertTrue(result.endswith('\r\n'))
            self.assertEqual(remap_controls(result), (result, []))

    def test_prepare_mapping_applies_remap_once(self):
        raw = sample() + ('\r\n'.join(PERSONAL_ROWS) + '\r\n').encode()
        result, changed = prepare_mapping(raw)
        self.assertTrue(changed)
        self.assertIn(b'AutoLoop,4BeatLoop,Button', result)
        self.assertIn(b'ActivePartDrums,PAD1_PadMode4,DdjSxPad', result)
        self.assertIn(b'PAD5_Sampler,PAD5_PadMode4,DdjSxPad', result)
        self.assertIn(b'Stems,SamplerMode,Button,,9022,9122,9222,9322', result)
        self.assertIn(b'KeyShift,Sampler+Shift,Button', result)
        self.assertIn(b'MasterCue,MasterCue,Button,9663', result)
        self.assertEqual(prepare_mapping(result), (result, False))

    def test_customised_rows_are_left_alone_and_reported(self):
        rows = [r for r in PERSONAL_ROWS if not r.startswith(('TempoRange', 'PAD2_', 'Sampler,'))]
        rows.append('SlipReverse,PAD2_PadMode4,DdjSxPad,,9731,9931,9B31,9D31,,,,,,Fast;,escolha do usuario')
        rows.append('#4BeatLoop,4BeatLoop,Button,904D,0,1,,,,,,,,,linha comentada')
        text = '\n'.join(rows) + '\n'
        result, pending = remap_controls(text)
        self.assertEqual(pending, ['SYNC', 'modo STEMS', 'stems pad 2'])
        self.assertIn('SlipReverse,PAD2_PadMode4', result)
        self.assertIn('Master,Sync+LongPress,Button,,905C', result)
        self.assertIn('#4BeatLoop,4BeatLoop,Button,904D', result)
        self.assertIn('AutoLoop,4BeatLoop,Button,,9014', result)


class MasterBoostTests(unittest.TestCase):
    def test_default_override_and_limits(self):
        boost = launcher.master_boost_db
        self.assertEqual(boost({}), 12.0)
        self.assertEqual(boost({'REV1_MASTER_BOOST_DB': ' 3,5 '}), 3.5)
        self.assertEqual(boost({'REV1_MASTER_BOOST_DB': '0'}), 0.0)
        self.assertEqual(boost({'REV1_MASTER_BOOST_DB': '-4'}), 0.0)
        self.assertEqual(boost({'REV1_MASTER_BOOST_DB': '40'}), 12.0)
        for bad in ('alto', 'nan', ''):
            self.assertEqual(boost({'REV1_MASTER_BOOST_DB': bad}), 12.0)

    def test_script_sets_boost_before_the_hooks(self):
        script = launcher.compose_script('/* base */', 4.5)
        self.assertTrue(script.startswith('globalThis.REV1_MASTER_BOOST_DB = 4.5;\n'))
        order = [script.index(mark) for mark in ('createRev1FxCueState', '/* base */', 'midiOutShortMsg',
                                                 'ganho extra do master')]
        self.assertEqual(order, sorted(order))


class FakeActivator:
    def __init__(self, failures=0):
        self.failures, self.calls, self.disposed = failures, 0, 0
        self.activated = threading.Event()

    def activate(self):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError('mapa ainda nao existe')
        self.activated.set()
        return {'status': 'active'}

    def dispose(self):
        self.disposed += 1


class JogAutoTests(unittest.TestCase):
    def make(self, failures=0, attempts=4):
        logs = []
        auto = launcher.JogAuto(logs.append, delay=0.01, attempts=attempts)
        auto.activator = FakeActivator(failures)
        return auto, logs

    def test_activates_after_rev1_input_with_retry(self):
        auto, logs = self.make(failures=2)
        auto.message('FX/CUE: saida REV1 identificada')
        self.assertIsNone(auto.worker)
        auto.message(launcher.JogAuto.CONNECTED)
        auto.message(launcher.JogAuto.CONNECTED)
        self.assertTrue(auto.activator.activated.wait(5))
        auto.worker.join(5)
        self.assertEqual(auto.activator.calls, 3)
        self.assertEqual(sum('falhou' in line for line in logs), 2)
        self.assertTrue(any('ativos' in line for line in logs))
        # Uma reconexao dispara uma nova ativacao.
        auto.message(launcher.JogAuto.CONNECTED)
        auto.worker.join(5)
        self.assertEqual(auto.activator.calls, 4)

    def test_gives_up_and_reports(self):
        auto, logs = self.make(failures=99, attempts=2)
        auto.message(launcher.JogAuto.CONNECTED)
        auto.worker.join(5)
        self.assertEqual(auto.activator.calls, 2)
        self.assertIn('NAO ativados', logs[-1])

    def test_closing_disposes_only_while_rekordbox_is_alive(self):
        auto, _ = self.make()
        auto.closing(False)
        self.assertEqual(auto.activator.disposed, 0)
        auto.closing(True)
        self.assertEqual(auto.activator.disposed, 1)
        # Depois de encerrado, uma conexao tardia nao ativa nada.
        auto.message(launcher.JogAuto.CONNECTED)
        auto.worker.join(5)
        self.assertEqual(auto.activator.calls, 0)

    def test_ignores_messages_before_attach(self):
        auto = launcher.JogAuto(lambda text: None)
        auto.message(launcher.JogAuto.CONNECTED)
        self.assertIsNone(auto.worker)


if __name__ == '__main__':
    unittest.main()
