import unittest

import vigia_processos as vigia

APP = '/Users/teste/Applications/rekordbox REV1 Integrado 6.8.5.app'
EXE = APP + '/Contents/MacOS/rekordbox'
AGENT = APP + '/Contents/MacOS/rekordboxAgent.app/Contents/MacOS/rekordboxAgent'
OTHER = '/Users/teste/Applications/rekordbox REV1 Completo 6.8.5.app/Contents/MacOS/rekordbox'


class FakeTable:
    def __init__(self, snapshots):
        self.snapshots = list(snapshots)

    def snapshot(self):
        return self.snapshots.pop(0) if len(self.snapshots) > 1 else self.snapshots[0]


def system(count=3):
    return [(pid, '/usr/libexec/servico%d' % (pid % 2)) for pid in range(1, count + 1)]


class SelectionTests(unittest.TestCase):
    def test_only_the_watched_application_is_selected(self):
        processes = system() + [(100, EXE), (101, AGENT), (102, OTHER), (103, APP + ' copia/x'), (104, '')]
        self.assertEqual(vigia.app_processes(processes, APP + '/'), [(100, EXE), (101, AGENT)])
        self.assertEqual(vigia.main_copies(processes, APP), [100])

    def test_census_counts_by_executable_name(self):
        processes = [(1, EXE), (2, EXE), (3, AGENT), (4, ''), (5, OTHER)]
        self.assertEqual(vigia.census(processes), [('rekordbox', 3), ('(sem caminho)', 1), ('rekordboxAgent', 1)])
        self.assertEqual(vigia.census(processes, limit=1), [('rekordbox', 3)])

    def test_a_few_copies_are_normal(self):
        self.assertFalse(vigia.should_stop(list(range(vigia.COPY_LIMIT + 1))))
        self.assertTrue(vigia.should_stop(list(range(vigia.COPY_LIMIT + 2))))


class WatchTests(unittest.TestCase):
    def run_watch(self, snapshots, ticks):
        lines, killed, remaining = [], [], [ticks]

        def running():
            remaining[0] -= 1
            return remaining[0] >= 0
        stopped = vigia.watch(FakeTable(snapshots), APP, 3600, 1, lines.append,
                              kill=lambda pid, sig: killed.append((pid, sig)), sleep=lambda _: None, running=running)
        return lines, killed, stopped

    def test_normal_run_only_reports(self):
        opened = system() + [(100, EXE), (101, AGENT), (102, EXE)]
        lines, killed, stopped = self.run_watch([system(), opened, opened, opened], 3)
        self.assertEqual((killed, stopped), ([], 0))
        self.assertIn('Vigia de processos: 3 processos agora', lines[0])
        self.assertEqual(len([line for line in lines if 'copias do executavel principal: 2' in line]), 1)
        self.assertIn('pico 6', lines[-3])
        self.assertIn('processos do aplicativo ainda abertos: 3', lines[-1])

    def test_accumulated_copies_stop_only_the_application(self):
        bomb = system() + [(101, AGENT), (102, OTHER)] + [(1000 + n, EXE) for n in range(vigia.COPY_LIMIT + 2)]
        after = system() + [(102, OTHER)]
        lines, killed, stopped = self.run_watch([system(), bomb, after, after], 2)
        self.assertEqual(stopped, vigia.COPY_LIMIT + 3)
        self.assertEqual({pid for pid, _ in killed}, {101} | {1000 + n for n in range(vigia.COPY_LIMIT + 2)})
        self.assertTrue(all(sig == 9 for _, sig in killed))
        self.assertTrue(any('PROTECAO ACIONADA - %d copias' % (vigia.COPY_LIMIT + 2) in line for line in lines))
        self.assertIn('processos encerrados pela protecao: %d' % (vigia.COPY_LIMIT + 3), lines[-3])
        self.assertIn('rekordbox x%d' % (vigia.COPY_LIMIT + 3), lines[-2])
        self.assertIn('processos do aplicativo ainda abertos: 0', lines[-1])

    def test_a_process_that_already_ended_does_not_break_the_watch(self):
        bomb = [(1000 + n, EXE) for n in range(vigia.COPY_LIMIT + 2)]

        def kill(pid, sig):
            raise ProcessLookupError(pid)
        lines = []
        remaining = [1]

        def running():
            remaining[0] -= 1
            return remaining[0] >= 0
        stopped = vigia.watch(FakeTable([[], bomb, []]), APP, 3600, 1, lines.append, kill=kill,
                              sleep=lambda _: None, running=running)
        self.assertEqual(stopped, 0)
        self.assertTrue(any('PROTECAO ACIONADA' in line for line in lines))


class DiagnosticSummaryTests(unittest.TestCase):
    def test_counts_processes_by_user_and_name(self):
        import diagnostico
        listing = ('root             /sbin/launchd\n'
                   'ian              /Users/ian/Applications/rekordbox REV1 Integrado 6.8.5.app/Contents/MacOS/rekordbox\n'
                   'ian              /Users/ian/Applications/rekordbox REV1 Integrado 6.8.5.app/Contents/MacOS/rekordbox\n'
                   'ian              /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal\n'
                   '\n')
        self.assertEqual(diagnostico.process_summary(listing, 'ian'),
                         (4, 3, [('rekordbox', 2), ('Terminal', 1), ('launchd', 1)]))
        self.assertEqual(diagnostico.process_summary(listing, 'ian', limit=1)[2], [('rekordbox', 2)])
        self.assertEqual(diagnostico.process_summary('', 'ian'), (0, 0, []))


if __name__ == '__main__':
    unittest.main()
