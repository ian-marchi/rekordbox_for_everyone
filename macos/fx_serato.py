#!/usr/bin/env python3
"""FX no estilo Serato na REV1 (rekordbox 6.8.5 Intel): os botoes FX 1-3 selecionam
e a alavanca aplica. Vale enquanto este programa estiver aberto."""
import argparse
from pathlib import Path
import subprocess
import sys
import threading

import diagnostico_fx_led
import diagnostico_jogs
import install
import preparar_diagnostico

HERE = Path(__file__).resolve().parent
STATE = HERE.parent / 'windows' / 'rev1_fx_cue_state.js'
COPIES = {
    'diagnostico': lambda: preparar_diagnostico.DESTINATION,
    'completo': lambda: install.COMPLETE_DESTINATION,
    'stems': lambda: install.STEMS_DESTINATION,
    'rev1': lambda: install.DESTINATION,
}


def compose_script(led_stems=False):
    """Maquina de selecao do Windows + logica do Mac + adaptador MIDI do 6.8.5."""
    parts = [STATE, HERE / 'fx_profile.js', HERE / 'fx_serato_hook.js']
    if led_stems:
        parts += [HERE / 'stems_led.js', HERE / 'stems_led_hook.js']
    return '\n'.join(part.read_text(encoding='utf-8') for part in parts)


def describe(message):
    if message.get('type') == 'send':
        return str(message.get('payload'))
    return 'ERRO no adaptador: ' + str(message.get('description', message))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--copia', choices=sorted(COPIES), default='diagnostico',
                        help='copia do rekordbox que esta aberta (padrao: a de diagnostico)')
    parser.add_argument('--led-stems', action='store_true',
                        help='aplicar tambem a inversao experimental dos LEDs dos pads de stems')
    args = parser.parse_args(argv)
    source = compose_script(args.led_stems)
    if sys.platform != 'darwin':
        raise RuntimeError('Execute no Mac com a copia REV1 do rekordbox aberta.')
    import frida
    executable = install.inspect_app(COPIES[args.copia]()).resolve(strict=True)
    diagnostico_jogs.check_executable(executable)
    binary = executable.read_bytes()
    if any(binary[offset:offset + len(expected)] != expected
           for offset, expected in diagnostico_fx_led.METHODS.items()):
        raise ValueError('Metodos MIDI diferentes do build analisado.')
    device = frida.get_local_device()
    processes = [p.pid for p in device.enumerate_processes() if p.name == 'rekordbox']
    if len(processes) != 1:
        raise RuntimeError('Abra somente a copia REV1 escolhida e tente novamente.')
    result = subprocess.run(['/bin/ps', '-p', str(processes[0]), '-o', 'comm='],
                            capture_output=True, text=True, check=True)
    if Path(result.stdout.strip()).resolve() != executable:
        raise RuntimeError('O rekordbox aberto nao e a copia REV1 escolhida (--copia).')
    done = threading.Event()
    session = device.attach(processes[0])
    session.on('detached', lambda *details: done.set())
    try:
        script = session.create_script(source)
        script.on('message', lambda message, data: print(describe(message), flush=True))
        script.load()
        print('Botoes FX 1-3 selecionam; a alavanca aplica. Deixe os efeitos desligados na tela', flush=True)
        print('antes do primeiro uso. Mantenha este Terminal aberto; Ctrl+C encerra.', flush=True)
        done.wait()
        print('O rekordbox foi fechado ou a conexao terminou.')
    finally:
        try:
            session.detach()
        except frida.InvalidOperationError:
            pass


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nFX estilo Serato encerrado; os botoes FX voltam ao comportamento do mapeamento.')
    except Exception as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
