#!/usr/bin/env python3
"""Aplica temporariamente a inversao experimental de LEDs na copia de diagnostico."""
import json
from pathlib import Path
import subprocess
import sys
import threading

import diagnostico_fx_led
import diagnostico_jogs
import install
import preparar_diagnostico

HERE = Path(__file__).resolve().parent


def main():
    if sys.platform != 'darwin':
        raise RuntimeError('Execute no Mac com a copia de diagnostico aberta.')
    import frida
    executable = install.inspect_app(preparar_diagnostico.DESTINATION).resolve(strict=True)
    diagnostico_jogs.check_executable(executable)
    binary = executable.read_bytes()
    if any(binary[offset:offset + len(expected)] != expected
           for offset, expected in diagnostico_fx_led.METHODS.items()):
        raise ValueError('Metodos MIDI diferentes do build analisado.')
    device = frida.get_local_device()
    processes = [p.pid for p in device.enumerate_processes() if p.name == 'rekordbox']
    if len(processes) != 1:
        raise RuntimeError('Abra somente a copia REV1 de diagnostico.')
    result = subprocess.run(['/bin/ps', '-p', str(processes[0]), '-o', 'comm='],
                            capture_output=True, text=True, check=True)
    if Path(result.stdout.strip()).resolve() != executable:
        raise RuntimeError('O processo aberto nao e a copia REV1 de diagnostico.')
    done = threading.Event()
    session = device.attach(processes[0])
    session.on('detached', lambda *args: done.set())
    try:
        source = '\n'.join((HERE / name).read_text(encoding='utf-8')
                           for name in ('stems_led.js', 'stems_led_hook.js'))
        script = session.create_script(source)
        script.on('message', lambda message, data: print(json.dumps(
            message.get('payload', message), ensure_ascii=False), flush=True))
        script.load()
        print('Mantenha este terminal aberto; Ctrl+C encerra a correcao.', flush=True)
        done.wait()
    finally:
        try:
            session.detach()
        except frida.InvalidOperationError:
            pass


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nCorrecao encerrada.')
    except Exception as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
