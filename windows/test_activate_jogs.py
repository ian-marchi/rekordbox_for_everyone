import json
import unittest

import activate_jogs


class FakeExports:
    def __init__(self, script):
        self.script = script

    def activate(self, address):
        self.script.session.activated.append(address)
        return {'decks': [3, 4], 'bindings': 12, 'status': 'active'}

    def dispose(self):
        self.script.session.disposed += 1
        return 'cleaned'


class FakeScript:
    def __init__(self, session, source):
        self.session, self.source, self.handler, self.unloaded = session, source, None, False
        self.exports_sync = FakeExports(self)

    def on(self, event, handler):
        self.handler = handler

    def load(self):
        if 'jog mapping scan ready' in self.source:
            self.handler({'type': 'send', 'payload': 'jog mapping scan ready'}, None)
            for item in self.session.scan:
                self.handler(item, None)
        else:
            self.session.trial = self

    def unload(self):
        self.unloaded = True


class FakeSession:
    def __init__(self, scan):
        self.scan, self.scripts, self.activated, self.disposed, self.trial = scan, [], [], 0, None

    def create_script(self, source):
        script = FakeScript(self, source)
        self.scripts.append(script)
        return script


def found(*addresses):
    items = [{'type': 'send', 'payload': json.dumps({'stage': 'map', 'address': a, 'entries': {}})}
             for a in addresses]
    return items + [{'type': 'send', 'payload': json.dumps({'stage': 'done'})}]


class JogActivatorTests(unittest.TestCase):
    def test_activates_unique_map_and_reuses_trial_script(self):
        logs = []
        session = FakeSession(found('0x1234'))
        activator = activate_jogs.JogActivator(session, logs.append)
        self.assertEqual(activator.activate(timeout=1)['status'], 'active')
        self.assertEqual(session.activated, ['0x1234'])
        self.assertTrue(session.scripts[0].unloaded)
        self.assertEqual(activator.activate(timeout=1), {'status': 'already-active'})
        self.assertEqual(len(session.scripts), 2)
        # O rekordbox destruiu o mapa (reconexao): uma nova ativacao procura de novo.
        session.trial.handler({'type': 'send', 'payload': 'jog34: recursos liberados ao desconectar'}, None)
        self.assertFalse(activator.active)
        self.assertIn('jog34: recursos liberados ao desconectar', logs)
        session.scan = found('0x5678')
        activator.activate(timeout=1)
        self.assertEqual(session.activated, ['0x1234', '0x5678'])
        self.assertEqual(len(session.scripts), 3)
        activator.dispose()
        self.assertEqual(session.disposed, 1)
        activator.dispose()
        self.assertEqual(session.disposed, 1)

    def test_refuses_missing_or_ambiguous_map(self):
        for scan in (found(), found('0x1', '0x2')):
            session = FakeSession(scan)
            activator = activate_jogs.JogActivator(session)
            with self.assertRaisesRegex(RuntimeError, 'forma unica'):
                activator.activate(timeout=1)
            self.assertEqual(session.activated, [])
            self.assertFalse(activator.active)
            self.assertTrue(session.scripts[0].unloaded)

    def test_reports_script_error_and_timeout(self):
        session = FakeSession([{'type': 'error', 'description': 'ReferenceError: x'}])
        with self.assertRaisesRegex(RuntimeError, 'ReferenceError'):
            activate_jogs.JogActivator(session).activate(timeout=1)
        session = FakeSession([])
        with self.assertRaisesRegex(RuntimeError, 'Tempo esgotado'):
            activate_jogs.JogActivator(session).activate(timeout=0.05)
        self.assertTrue(session.scripts[0].unloaded)


if __name__ == '__main__':
    unittest.main()
