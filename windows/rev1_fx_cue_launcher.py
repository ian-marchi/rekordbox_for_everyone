"""Launcher experimental para os controles FX/CUE da REV1 no rekordbox 7.2.14."""
import csv
from datetime import datetime
import hashlib
import io
import os
from pathlib import Path
import re
import sys
import tempfile
import threading

import activate_jogs
import rev1_launcher as base

HERE = Path(__file__).resolve().parent
MAPPING = Path(os.environ['APPDATA']) / 'Pioneer' / 'rekordbox6' / 'MidiMappings' / 'DDJ-REV1.midi.csv'


# Modo Sampler: pads 1-4 passam a ligar/desligar as partes da faixa (stems).
STEM_PADS = {1: ('ActivePartDrums', 'ACTIVE PART DRUMS'), 2: ('ActivePartVocal', 'ACTIVE PART VOCAL'),
             3: ('ActivePartInst', 'ACTIVE PART INST'), 4: ('ActivePartBass', 'ACTIVE PART BASS')}
SYNC_HOLD = re.compile(r'9[0-3]60', re.I)
SYNC_SHIFT = re.compile(r'9[0-3]5C', re.I)

# Ganho extra do master em dB, somado a curva do knob MASTER LEVEL (0 desliga).
# A variavel de ambiente REV1_MASTER_BOOST_DB substitui o padrao; o limite evita exageros.
MASTER_BOOST_DB = 12.0
MASTER_BOOST_MAX_DB = 12.0


def master_boost_db(environ=None):
    raw = (os.environ if environ is None else environ).get('REV1_MASTER_BOOST_DB', '').strip().replace(',', '.')
    try:
        value = float(raw) if raw else MASTER_BOOST_DB
    except ValueError:
        value = MASTER_BOOST_DB
    if value != value:
        value = MASTER_BOOST_DB
    return round(min(max(value, 0.0), MASTER_BOOST_MAX_DB), 1)


def compose_script(base_script, boost_db):
    parts = [f'globalThis.REV1_MASTER_BOOST_DB = {float(boost_db)!r};',
             (HERE / 'rev1_fx_cue_state.js').read_text(encoding='utf-8'), base_script,
             (HERE / 'rev1_fx_cue_hook.js').read_text(encoding='utf-8'),
             (HERE / 'rev1_master_boost.js').read_text(encoding='utf-8')]
    return '\n'.join(parts)


def _swap_note(fields, wanted):
    """Troca 5C <-> 60 nos codigos de entrada/saida de uma linha de SYNC."""
    result = list(fields)
    for index in range(3, min(len(result), 13)):
        code = result[index]
        if SYNC_HOLD.fullmatch(code) or SYNC_SHIFT.fullmatch(code):
            result[index] = code[:2] + wanted
    return result


def remap_controls(text):
    """Troca a funcao de controles ja mapeados, preservando as demais linhas.

    Retorna (texto, pendencias). Cada linha e identificada pelo nome do controle
    (segunda coluna); uma linha ausente ou personalizada fica como pendencia e
    nao e alterada.
    """
    lines = text.splitlines(keepends=True)
    parsed = []
    for line in lines:
        body = line.rstrip('\r\n')
        fields = body.split(',')
        usable = len(fields) > 3 and not fields[0].startswith('#') and '"' not in body
        parsed.append((fields if usable else None, line[len(body):]))
    done = set()

    def rename(fields, old, new, comment, key):
        if fields[0] == old:
            fields[0] = new
            if len(fields) == 15:
                fields[14] = comment
        if fields[0] == new:
            done.add(key)

    master = next((f for f, _ in parsed if f and f[:2] == ['Master', 'Sync+LongPress']), None)
    tempo = next((f for f, _ in parsed if f and f[:2] == ['TempoRange', 'Sync+Shift']), None)
    for fields, _ in parsed:
        if not fields:
            continue
        if fields[1] == '4BeatLoop':
            rename(fields, '4BeatLoop', 'AutoLoop', 'Auto Loop On/Off', 'AUTO LOOP')
        if fields[1] == 'SamplerMode':
            # O botao SAMPLER passa a abrir o modo de pads STEMS do rekordbox (funcao da DDJ-GRV6).
            rename(fields, 'Sampler', 'Stems', 'STEMS Mode On/Off', 'modo STEMS')
        for pad, (function, comment) in STEM_PADS.items():
            if fields[1] == f'PAD{pad}_PadMode4':
                rename(fields, f'PAD{pad}_Sampler', function, comment, f'stems pad {pad}')
    if master is not None and tempo is not None:
        # A REV1 envia 9n60 ao segurar SYNC e 9n5C com SHIFT+SYNC. Segurar passa
        # a definir o deck Master; 9n5C e tratado pelo launcher (desligar sync).
        master[:] = _swap_note(master, '60')
        tempo[:] = _swap_note(tempo, '5C')
        if any(SYNC_HOLD.fullmatch(code) for code in master[3:8]):
            done.add('SYNC')
    wanted = ['AUTO LOOP', 'SYNC', 'modo STEMS'] + [f'stems pad {pad}' for pad in STEM_PADS]
    result = ''.join(line if fields is None else ','.join(fields) + end
                     for line, (fields, end) in zip(lines, parsed))
    return result, [name for name in wanted if name not in done]


def prepare_mapping(original):
    text, _ = remap_controls(original.decode('utf-8-sig'))
    remapped = text.encode('utf-8') != original
    rows = list(csv.reader(io.StringIO(text, newline='')))
    if not rows or rows[0][:3] != ['@file', '1', 'DDJ-REV1']:
        raise ValueError('Cabecalho MIDI REV1 inesperado.')
    for side, channel in ((1, '94'), (2, '95')):
        for slot in range(1, 4):
            function = f'FX{side}-{slot}On'
            code = f'{channel}{0x6f + slot:02X}'
            if not any(len(r) > 3 and r[1] == function and r[3].upper() == code for r in rows):
                raise ValueError(f'Mapeamento esperado nao encontrado: {function} = {code}.')
    for side, channel in ((1, '94'), (2, '95')):
        for direction, note in (('Down', '06'), ('Up', '07')):
            function, code = f'FX{side}-1Beat{direction}', channel + note
            if not any(len(r) > 3 and r[1] == function and r[3].upper() == code for r in rows):
                raise ValueError(f'Mapeamento esperado nao encontrado: {function} = {code}.')
    beat_rows = []
    for side, channel in ((1, '94'), (2, '95')):
        for slot, direction, note in ((2, 'Down', '7A'), (3, 'Down', '7B'),
                                      (2, 'Up', '7C'), (3, 'Up', '7D')):
            beat_rows.append((channel + note, f'FX{side}-{slot}Beat{direction}'))
    wanted = {'B60C': 'HeadphonesMix', '9663': 'MasterCue', **dict(beat_rows)}
    found = set()
    for r in rows:
        if len(r) <= 3 or r[0].startswith('#'):
            continue
        code = r[3].upper()
        if code in wanted:
            if r[1] != wanted[code]:
                raise ValueError(f'O codigo {code} ja esta atribuido a outra funcao.')
            found.add(code)
    if found == set(wanted):
        return (text.encode('utf-8'), True) if remapped else (original, False)
    newline = '\r\n' if b'\r\n' in original else '\n'
    output = io.StringIO(newline='')
    writer = csv.writer(output, lineterminator=newline)
    if 'B60C' not in found:
        writer.writerow(['HeadphonesMix', 'HeadphonesMix', 'KnobSliderHiRes', 'B60C',
                         '', '', '', '', '', '', '', '', '', '', 'FX/CUE: mistura de fone'])
    if '9663' not in found:
        writer.writerow(['MasterCue', 'MasterCue', 'Button', '9663', '', '', '', '',
                         '9663', '', '', '', '', '', 'FX/CUE: monitorar master'])
    for code, function in beat_rows:
        if code not in found:
            writer.writerow([function, function, 'Button', code, '', '', '', '',
                             '', '', '', '', '', '', 'FX: beat em grupo'])
    prefix = text if text.endswith(('\n', '\r')) else text + newline
    return (prefix + output.getvalue()).encode('utf-8'), True


class JogAuto:
    """Ativa os jogs 3/4 sempre que o launcher identifica a entrada MIDI da REV1."""
    CONNECTED = 'FX/CUE: entrada REV1 identificada'

    def __init__(self, log, delay=6.0, attempts=4):
        self.log, self.delay, self.attempts = log, delay, attempts
        self.activator = None
        self.stop = threading.Event()
        self.worker = None
        self.lock = threading.Lock()

    def attached(self, session):
        self.activator = activate_jogs.JogActivator(session, self.log)

    def message(self, payload):
        if payload != self.CONNECTED or self.activator is None:
            return
        with self.lock:
            if self.worker is not None and self.worker.is_alive():
                return
            self.worker = threading.Thread(target=self.run, name='rev1-jogs', daemon=True)
            self.worker.start()

    def run(self):
        for attempt in range(1, self.attempts + 1):
            # O mapa do controlador so existe alguns segundos apos a conexao.
            if self.stop.wait(self.delay):
                return
            try:
                result = self.activator.activate()
                self.log(f'Jogs 3/4: ativos ({result}).')
                return
            except Exception as exc:
                if self.stop.is_set():
                    return
                self.log(f'Jogs 3/4: tentativa {attempt} de {self.attempts} falhou: {exc}')
        self.log('Jogs 3/4: NAO ativados. Reconecte a REV1 ou execute ativar-jogs-3-4.cmd.')

    def closing(self, alive):
        self.stop.set()
        worker = self.worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(5)
        if alive and self.activator is not None:
            self.activator.dispose()


def atomic_replace(path, content):
    fd, tmp = tempfile.mkstemp(prefix='.rev1-fx-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(content)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    if not base.EXE.is_file() or hashlib.sha256(base.EXE.read_bytes()).hexdigest() != base.EXPECTED_SHA256:
        raise RuntimeError('Executavel rekordbox diferente do build testado.')
    device = base.frida.get_local_device()
    if any(p.name.lower() == 'rekordbox.exe' for p in device.enumerate_processes()):
        raise RuntimeError('Feche o rekordbox antes de iniciar o perfil FX/CUE.')
    if not MAPPING.is_file():
        MAPPING.parent.mkdir(parents=True, exist_ok=True)
        with MAPPING.open('xb') as output:
            output.write((HERE / 'DDJ-REV1.midi.csv').read_bytes())
        base.log(f'Mapeamento pessoal inicial criado: {MAPPING}')
    before = MAPPING.read_bytes()
    after, changed = prepare_mapping(before)
    if changed:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        backup = MAPPING.with_name(f'DDJ-REV1.before-fx-cue-{stamp}.backup')
        with backup.open('xb') as output:
            output.write(before)
        atomic_replace(MAPPING, after)
        base.log(f'Mapeamento atualizado; backup: {backup}')
    for pending in remap_controls(after.decode('utf-8-sig'))[1]:
        base.log(f'Aviso: {pending} nao foi remapeado (linha ausente ou personalizada).')
    base.SCRIPT = compose_script(base.SCRIPT, master_boost_db())
    try:
        base.main(JogAuto(base.log))
    except Exception:
        if changed and MAPPING.read_bytes() == after:
            atomic_replace(MAPPING, before)
            base.log('Falha ao iniciar: mapeamento anterior restaurado.')
        raise


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        base.log(f'ERRO perfil FX/CUE: {exc}')
        sys.exit(1)
