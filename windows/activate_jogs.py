"""Ativa os jogs 3/4 da REV1 no rekordbox 7.2.14 aberto pelo launcher.

O launcher (iniciar.cmd) usa JogActivator automaticamente. Executar este arquivo
diretamente continua possivel para ativar os jogs em um rekordbox ja aberto;
nesse caso mantenha a janela aberta.
"""
import hashlib
import json
from pathlib import Path
import sys
import threading

HERE = Path(__file__).resolve().parent
EXE = Path(r'C:\Program Files\rekordbox\rekordbox 7.2.14\rekordbox.exe')
EXPECTED = 'f96386b16ec36c9f319c16a14afb47abbe73c5aaeb9b49165a855f692476fb70'
RELEASED = 'jog34: recursos liberados'


class JogActivator:
    """Localiza o mapa da REV1 na sessao Frida e associa processadores aos decks 3/4."""

    def __init__(self, session, log=print):
        self.session = session
        self.log = log
        self.trial = None
        self.active = False
        self._lock = threading.Lock()

    def _find_maps(self, timeout):
        completed = threading.Event()
        maps, errors = [], []

        def on_scan(message, data):
            if message.get('type') == 'error':
                errors.append(message.get('description', str(message)))
                completed.set()
                return
            try:
                item = json.loads(message.get('payload', ''))
            except (ValueError, TypeError):
                return
            if not isinstance(item, dict):
                return
            if item.get('stage') == 'map':
                maps.append(item['address'])
            elif item.get('stage') == 'done':
                completed.set()

        scanner = self.session.create_script(
            (HERE / 'inspect_jog_mapping_live.js').read_text(encoding='utf-8'))
        scanner.on('message', on_scan)
        scanner.load()
        try:
            finished = completed.wait(timeout)
        finally:
            scanner.unload()
        if errors:
            raise RuntimeError('Erro ao procurar o mapa da REV1: ' + errors[0])
        if not finished:
            raise RuntimeError('Tempo esgotado ao procurar o mapa da REV1.')
        return maps

    def _on_trial(self, message, data):
        payload = message.get('payload', message)
        if isinstance(payload, str) and payload.startswith(RELEASED):
            self.active = False
        self.log(str(payload))

    def activate(self, timeout=60):
        """Associa os processadores; devolve o resultado ou lanca RuntimeError."""
        with self._lock:
            if self.active:
                return {'status': 'already-active'}
            maps = self._find_maps(timeout)
            if len(maps) != 1:
                raise RuntimeError(f'Mapa da REV1 nao encontrado de forma unica ({len(maps)}).')
            if self.trial is None:
                trial = self.session.create_script(
                    (HERE / 'jog34_live_trial.js').read_text(encoding='utf-8'))
                trial.on('message', self._on_trial)
                trial.load()
                self.trial = trial
            result = self.trial.exports_sync.activate(maps[0])
            self.active = True
            return result

    def dispose(self):
        """Desfaz as associacoes enquanto o rekordbox ainda esta aberto."""
        with self._lock:
            if self.trial is not None and self.active:
                self.trial.exports_sync.dispose()
            self.active = False


def main():
    sys.path.insert(0, str(HERE / 'frida_runtime'))
    import frida
    if hashlib.sha256(EXE.read_bytes()).hexdigest() != EXPECTED:
        raise RuntimeError('O executavel nao corresponde a versao testada.')
    device = frida.get_local_device()
    processes = [p.pid for p in device.enumerate_processes() if p.name.lower() == 'rekordbox.exe']
    if len(processes) != 1:
        raise RuntimeError('Abra exatamente uma instancia do rekordbox pelo launcher.')
    detached = threading.Event()
    session = device.attach(processes[0])
    session.on('detached', lambda *args: detached.set())
    activator = JogActivator(session, lambda text: print(text, flush=True))
    try:
        print('Procurando o mapa da REV1; aguarde...', flush=True)
        print(activator.activate(), flush=True)
        print('Jogs 3/4 ativos. Mantenha esta janela aberta; feche o rekordbox ao terminar.', flush=True)
        detached.wait()
    finally:
        if not detached.is_set():
            print('Desativando os jogs experimentais...', flush=True)
            activator.dispose()
        try:
            session.detach()
        except frida.InvalidOperationError:
            pass


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
