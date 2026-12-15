#!/usr/bin/env python3
"""Instalador experimental para o rekordbox 6.8.5.0002 para macOS x86-64."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

import macho

HERE = Path(__file__).resolve().parent
DEFAULT_APP = Path('/Applications/rekordbox 6/rekordbox.app')
DESTINATION = Path.home() / 'Applications' / 'rekordbox REV1 6.8.5.app'
STEMS_DESTINATION = Path.home() / 'Applications' / 'rekordbox REV1 Stems 6.8.5.app'
COMPLETE_DESTINATION = Path.home() / 'Applications' / 'rekordbox REV1 Completo 6.8.5.app'
INTEGRATED_DESTINATION = Path.home() / 'Applications' / 'rekordbox REV1 Integrado 6.8.5.app'
ORIGINAL_SHA256 = 'ba9a80ea5fdb01f1981d8b05cc6b35c9b9bd480919aab58184ea3c89b90f50c5'
PATCHED_SHA256 = '15c0752720562f7658c72ee2f0ef47f50132b9196d3013431be787ef83f012d9'
MAPPING_SHA256 = 'd2e95ba0a2cd4f29a3a06ef0478d4a587eb7da845504ecbfed4f5e5a35b88fcc'
VERSION = '6.8.5.0002'
NAME_OFFSET = 0x3eb1b23
PID_OFFSETS = (0xff82b5, 0xff8815)
GETTER_PREFIX = bytes.fromhex('554889e5b8450000005dc3')
MAP_NAME = 'DDJ-REV1.midi.csv'

# Perfil integrado: o agente REV1 (rev1_agent.js) roda dentro da copia do rekordbox,
# carregado pelo Frida Gadget oficial. Nada precisa ser executado depois da instalacao.
GADGET_NAME = 'frida-gadget-16.5.9-macos-universal.dylib.xz'
GADGET_URL = 'https://github.com/frida/frida/releases/download/16.5.9/' + GADGET_NAME
GADGET_XZ_SIZE = 19085772
GADGET_XZ_SHA256 = '7d63bb06b75774eb484222b23c71b12496c24c137ecf7439d82600ba4d78830c'
GADGET_INTEL_SHA256 = '0ebd4259481aaafad6e79ad5ae629eb793aad050387d6050720a48358c6b44d1'
GADGET_CACHE = HERE / '.cache' / GADGET_NAME
GADGET_FOLDER = ('Contents', 'Resources', 'REV1')
GADGET_LOAD_PATH = '@executable_path/../Resources/REV1/FridaGadget.dylib'
AGENT_EXE_SHA256 = '1dc7b1a5c32f610ba4ec206574d89899d78a47476f5bb70ff7b39332af9dbc78'
AGENT_NAMES = ([b'FX%d-%dOnMomentary' % (side, slot) for side in (1, 2) for slot in (1, 2, 3)] +
               [b'FX%d-%dBeat%s' % (side, slot, way) for side in (1, 2) for slot in (2, 3) for way in (b'Down', b'Up')] +
               [b'MasterCue'])
AGENT_SOURCES = (HERE.parent / 'windows' / 'rev1_fx_cue_state.js', HERE / 'rev1_agent_core.js',
                 HERE / 'rev1_agent.js')
AGENT_LOG = Path.home() / 'Library' / 'Logs' / 'rekordbox-rev1.log'
MASTER_BOOST_DB = 12.0
MASTER_BOOST_MAX_DB = 12.0
PAGE_PROTECTION = 'com.apple.security.cs.disable-executable-page-protection'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def patch_binary(original):
    """Only patch the exact, statically examined Intel build."""
    if digest(original) != ORIGINAL_SHA256:
        raise ValueError('SHA-256 do executavel nao corresponde ao build analisado.')
    if original[NAME_OFFSET:NAME_OFFSET + 9] != b'DDJ-FLX4\0':
        raise ValueError('Nome FLX4 nao encontrado no local esperado.')
    if original.count(b'DDJ-FLX4\0') != 1:
        raise ValueError('Quantidade inesperada de nomes FLX4.')
    for offset in PID_OFFSETS:
        if original[offset - 5:offset + 6] != GETTER_PREFIX:
            raise ValueError('Uma instrucao PID nao corresponde ao build analisado.')
    out = bytearray(original)
    out[NAME_OFFSET:NAME_OFFSET + 8] = b'DDJ-REV1'
    for offset in PID_OFFSETS:
        out[offset] = 0x3f
    if digest(out) != PATCHED_SHA256:
        raise ValueError('Hash do executavel modificado inesperado.')
    return out


def stems_mapping(data):
    """Experimental: substitute three sampler-mode pads with track separation."""
    lines = data.splitlines(keepends=True)
    replacements = {1: b'ActivePartDrums', 2: b'ActivePartVocal', 3: b'ActivePartInst'}
    found = set()
    output = []
    for line in lines:
        fields = line.split(b',')
        if len(fields) > 1:
            for pad in range(1, 9):
                sampler = f'PAD{pad}_Sampler'.encode()
                if fields[0] == sampler and fields[1] == f'PAD{pad}_PadMode4'.encode():
                    found.add((pad, False))
                    if pad in replacements:
                        fields[0] = replacements[pad]
                        output.append(b','.join(fields))
                    break
                if fields[0] == sampler + b'+Shift' and fields[1] == f'PAD{pad}_PadMode4+Shift'.encode():
                    found.add((pad, True))
                    break
            else:
                output.append(line)
        else:
            output.append(line)
    if found != {(pad, shift) for pad in range(1, 9) for shift in (False, True)}:
        raise ValueError('Entradas do modo sampler nao correspondem ao mapeamento esperado.')
    return b''.join(output)


# Perfil completo: as mesmas trocas de funcao que o launcher do Windows faz no mapeamento.
# controle (2a coluna) -> (funcao atual, funcao nova, comentario, descricao)
COMPLETE_REMAPS = {
    b'4BeatLoop': (b'4BeatLoop', b'AutoLoop', b'Auto Loop On/Off', 'AUTO LOOP com o tamanho do programa'),
    b'SamplerMode': (b'Sampler', b'Stems', b'STEMS Mode On/Off', 'botao SAMPLER abre o modo STEMS'),
    b'PAD1_PadMode4': (b'PAD1_Sampler', b'ActivePartDrums', b'ACTIVE PART DRUMS', 'pad 1 do Sampler = DRUMS'),
    b'PAD2_PadMode4': (b'PAD2_Sampler', b'ActivePartVocal', b'ACTIVE PART VOCAL', 'pad 2 do Sampler = VOCAL'),
    b'PAD3_PadMode4': (b'PAD3_Sampler', b'ActivePartInst', b'ACTIVE PART INST', 'pad 3 do Sampler = INST'),
    b'PAD4_PadMode4': (b'PAD4_Sampler', b'ActivePartBass', b'ACTIVE PART BASS', 'pad 4 do Sampler = BASS'),
}


def known_functions(binary):
    """Funcoes de mapeamento declaradas pelo executavel (csvname = "...")."""
    return set(re.findall(rb'csvname\s*=\s*"([A-Za-z0-9_+.\-]+)"', binary))


def object_names(binary, names):
    """Nomes de controle que o executavel traz como texto proprio.

    A lista csvname e a do MIDI Learn; os mapeamentos oficiais tambem usam nomes de
    objetos internos que nao estao nela (JogScratch, Shift, FX1-1OnMomentary na REV5).
    """
    return {name for name in names if b'\0' + name + b'\0' in binary}


def complete_mapping(data, known):
    """Troca funcoes de controles existentes, somente para o que este rekordbox conhece.

    Retorna (mapeamento, aplicadas, ignoradas). Os codigos MIDI e as demais
    linhas ficam iguais; uma funcao que o build nao declara e deixada como esta.
    """
    current = {old for old, _, _, _ in COMPLETE_REMAPS.values()}
    if not current <= known:
        raise ValueError('Nao foi possivel ler a lista de funcoes deste rekordbox; perfil completo nao aplicado.')
    applied, skipped, seen, output = [], [], set(), []
    for line in data.splitlines(keepends=True):
        body = line.rstrip(b'\r\n')
        fields = body.split(b',')
        remap = COMPLETE_REMAPS.get(fields[1]) if len(fields) == 15 else None
        if remap is None or fields[0] != remap[0]:
            output.append(line)
            continue
        old, new, comment, description = remap
        seen.add(fields[1])
        if new not in known:
            skipped.append(f'{description} (funcao {new.decode()} ausente neste rekordbox)')
            output.append(line)
            continue
        fields[0], fields[14] = new, comment
        output.append(b','.join(fields) + line[len(body):])
        applied.append(description)
    if seen != set(COMPLETE_REMAPS):
        raise ValueError('Controles do perfil completo nao correspondem ao mapeamento esperado.')
    return b''.join(output), applied, skipped


def input_codes(fields):
    """Codigos MIDI de entrada de uma linha (um por deck quando ha colunas de deck)."""
    code = fields[3].strip().upper()
    if len(code) != 4:
        return set()
    decks = [item.strip() for item in fields[4:8] if item.strip()]
    if not decks:
        return {code}
    try:
        return {b'%02X' % (int(code[:2], 16) + int(deck)) + code[2:] for deck in decks}
    except ValueError:
        return {code}


def agent_mapping(data, known):
    """Mapeamento usado junto com o agente REV1 (perfil integrado).

    Retorna (mapeamento, configuracao do agente, aplicadas, ignoradas). Acrescenta as
    linhas que o agente usa para falar com o rekordbox, em notas que a REV1 nao envia:
    94/95 74-76 = FXn-mOnMomentary (liga/desliga explicito) e 94/95 7A-7D = BEAT dos
    efeitos 2 e 3. Ativa a linha MASTER CUE, que no mapeamento original esta comentada,
    e troca os codigos de segurar SYNC e SHIFT+SYNC como no Windows.
    """
    lines = data.splitlines(keepends=True)
    parsed = [(line.rstrip(b'\r\n').split(b','), line[len(line.rstrip(b'\r\n')):]) for line in lines]
    if any(len(fields) != 15 for fields, _ in parsed):
        raise ValueError('Mapeamento com linha de formato inesperado; perfil integrado nao aplicado.')
    ending = b'\r\n' if b'\r\n' in data else b'\n'
    used = set()
    for fields, _ in parsed:
        used |= input_codes(fields)
    applied, skipped, config = [], [], {'sync': False, 'beats': False}

    def row(name, code, comment, output=b''):
        return ([name, name, b'Button', code, b'', b'', b'', b'', output, b'', b'', b'', b'', b'', comment], ending)

    def find(name, control):
        matches = [index for index, (fields, _) in enumerate(parsed) if fields[0] == name and fields[1] == control]
        if len(matches) != 1:
            raise ValueError('Linha %s do mapeamento nao encontrada; perfil integrado nao aplicado.' % name.decode())
        return matches[0]

    def insert_after(anchor, rows):
        for fields, _ in rows:
            if fields[3] in used:
                raise ValueError('O codigo %s ja esta em uso no mapeamento.' % fields[3].decode())
            used.add(fields[3])
        index = find(anchor, anchor)
        parsed[index + 1:index + 1] = rows

    momentary = [b'FX%d-%dOnMomentary' % (side, slot) for side in (1, 2) for slot in (1, 2, 3)]
    if not set(momentary) <= known:
        raise ValueError('Este rekordbox nao tem os controles FXn-mOnMomentary; perfil integrado nao aplicado.')
    for side in (1, 2):
        insert_after(b'FX%d-3On' % side, [
            row(b'FX%d-%dOnMomentary' % (side, slot), b'9%d%02X' % (3 + side, 0x73 + slot),
                b'REV1: FX%d-%d ligado/desligado pelo agente' % (side, slot)) for slot in (1, 2, 3)])
    applied.append('FX no estilo Serato (botoes selecionam, a alavanca aplica)')

    beats = [(b'FX%d-%dBeat%s' % (side, slot, direction), b'9%d%02X' % (3 + side, note))
             for side in (1, 2)
             for slot, direction, note in ((2, b'Down', 0x7a), (3, b'Down', 0x7b), (2, b'Up', 0x7c), (3, b'Up', 0x7d))]
    if {name for name, _ in beats} <= known:
        for side in (1, 2):
            insert_after(b'FX%d-1BeatUp' % side, [row(name, code, b'REV1: BEAT em grupo (agente)')
                                                   for name, code in beats if name.startswith(b'FX%d-' % side)])
        config['beats'] = True
        applied.append('botoes BEAT mudam os tres efeitos do lado')
    else:
        skipped.append('BEAT em grupo (funcoes FXn-mBeatDown/Up ausentes neste rekordbox)')

    if b'MasterCue' in known:
        index = find(b'#MasterCue', b'MasterCue')
        fields = parsed[index][0]
        if fields[3] != b'9663' or fields[8]:
            raise ValueError('Linha MasterCue inesperada; perfil integrado nao aplicado.')
        fields[0], fields[8], fields[14] = b'MasterCue', b'9663', b'Master CUE On/Off'
        applied.append('MASTER CUE (botao, LED e master no fone)')
    else:
        skipped.append('MASTER CUE (funcao MasterCue ausente neste rekordbox)')

    master = parsed[find(b'Master', b'Sync+LongPress')][0]
    tempo = parsed[find(b'TempoRange', b'Sync+Shift')][0]
    if master[3] != b'905C' or tempo[3] != b'9060' or tempo[8] != b'9060':
        raise ValueError('Linhas de SYNC inesperadas; perfil integrado nao aplicado.')
    # A REV1 envia 9n60 ao segurar SYNC e 9n5C com SHIFT+SYNC: segurar passa a definir o
    # deck Master e o 9n5C fica com o agente (desligar o SYNC).
    master[3], tempo[3], tempo[8] = b'9060', b'905C', b'905C'
    config['sync'] = True
    applied.append('SYNC no estilo Serato (SYNC liga, SHIFT+SYNC desliga, segurar = Master)')
    return b''.join(b','.join(fields) + end for fields, end in parsed), config, applied, skipped


def master_boost_db(value=None):
    """Ganho extra do master em dB, limitado a faixa aceita pelo agente."""
    if value is None:
        return MASTER_BOOST_DB
    if value != value or value < 0 or value > MASTER_BOOST_MAX_DB:
        raise ValueError('Ganho do master deve ficar entre 0 e %g dB.' % MASTER_BOOST_MAX_DB)
    return round(float(value), 1)


def agent_sources():
    for path in AGENT_SOURCES:
        if not path.is_file():
            raise FileNotFoundError('Arquivo do agente ausente (copie a pasta inteira do projeto): %s' % path)
    return [path.read_text(encoding='utf-8') for path in AGENT_SOURCES]


def agent_version():
    """Identifica o codigo do agente no registro (inicio do SHA-256 dos arquivos)."""
    return 'agente ' + digest('\n'.join(agent_sources()).encode('utf-8'))[:12]


def agent_script(config):
    """Script unico carregado pelo Frida Gadget: configuracao + maquina de estados + agente."""
    parts = ['globalThis.REV1_CONFIG = ' + json.dumps(config, sort_keys=True) + ';'] + agent_sources()
    return '\n'.join(parts).encode('utf-8')


def gadget_config():
    return json.dumps({'interaction': {'type': 'script', 'path': 'rev1-agent.js', 'on_change': 'ignore'}},
                      indent=2).encode('utf-8') + b'\n'


def gadget_candidates(path=None):
    if path is not None:
        return [path]
    return [GADGET_CACHE, HERE / GADGET_NAME, Path.home() / 'Downloads' / GADGET_NAME]


def gadget_archive(path=None, download=False):
    """Arquivo .xz oficial do Frida Gadget, sempre conferido pelo SHA-256 fixado aqui."""
    for candidate in gadget_candidates(path):
        if candidate.is_file():
            data = candidate.read_bytes()
            if digest(data) != GADGET_XZ_SHA256:
                raise ValueError('Frida Gadget com SHA-256 diferente do esperado: %s' % candidate)
            return data
    if path is not None:
        raise FileNotFoundError('Arquivo do Frida Gadget nao encontrado: %s' % path)
    if not download:
        raise RuntimeError('Frida Gadget ausente. Rode com --baixar-gadget (19 MB, de github.com/frida) '
                           'ou baixe %s e deixe na pasta Downloads.' % GADGET_URL)
    GADGET_CACHE.parent.mkdir(parents=True, exist_ok=True)
    partial = GADGET_CACHE.with_name(GADGET_CACHE.name + '.parcial')
    print('Baixando o Frida Gadget 16.5.9 de github.com/frida (19 MB)...')
    try:
        subprocess.run(['/usr/bin/curl', '--fail', '--location', '--silent', '--show-error',
                        '--proto', '=https', '--proto-redir', '=https', '--max-filesize', str(GADGET_XZ_SIZE),
                        '--output', str(partial), GADGET_URL], check=True)
        data = partial.read_bytes()
        if digest(data) != GADGET_XZ_SHA256:
            raise ValueError('O arquivo baixado nao corresponde ao Frida Gadget esperado (SHA-256 diferente).')
        os.replace(partial, GADGET_CACHE)
    finally:
        if partial.exists():
            partial.unlink()
    return data


def gadget_library(archive):
    """Parte Intel do Frida Gadget, conferida pelo SHA-256."""
    import lzma
    library = macho.thin_slice(lzma.decompress(archive))
    if digest(library) != GADGET_INTEL_SHA256:
        raise ValueError('Frida Gadget descompactado diferente do esperado.')
    return library


def agent_executable(patched):
    """Executavel REV1 que tambem carrega o Frida Gadget (carga fraca: sem ele, abre igual)."""
    out = macho.add_load_dylib(bytes(patched), GADGET_LOAD_PATH, weak=True)
    if digest(out) != AGENT_EXE_SHA256:
        raise ValueError('Hash do executavel com o agente inesperado.')
    return out


def agent_entitlements(raw):
    """Permissoes da copia integrada: as originais mais a que deixa o agente alterar codigo."""
    entitlements = plistlib.loads(raw) if raw.strip() else {}
    if not isinstance(entitlements, dict):
        raise ValueError('Entitlements do rekordbox inesperados.')
    entitlements[PAGE_PROTECTION] = True
    return plistlib.dumps(entitlements)


def sign_app(app):
    subprocess.run(['/usr/bin/codesign', '--force', '--deep', '--sign', '-',
                    '--preserve-metadata=entitlements,flags,runtime', str(app)], check=True)


def sign_integrated(app, workdir):
    """Assinatura local da copia integrada.

    O agente troca instrucoes do rekordbox em memoria; com o "hardened runtime" o macOS
    recusa. Depois da assinatura normal, o aplicativo principal e assinado de novo sem
    esse modo, mantendo as permissoes originais.
    """
    gadget = app.joinpath(*GADGET_FOLDER) / 'FridaGadget.dylib'
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(gadget)], check=True)
    sign_app(app)
    current = subprocess.run(['/usr/bin/codesign', '-d', '--entitlements', ':-', str(app)],
                             capture_output=True, check=True).stdout
    entitlements = Path(workdir) / 'entitlements.plist'
    entitlements.write_bytes(agent_entitlements(current))
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', '--entitlements', str(entitlements),
                    str(app)], check=True)
    details = subprocess.run(['/usr/bin/codesign', '-d', '--verbose=4', str(app)],
                             capture_output=True, check=True).stderr.decode('utf-8', 'replace')
    flags = [line for line in details.splitlines() if 'flags=' in line]
    print('Assinatura da copia integrada:', flags[0].strip() if flags else 'flags nao informadas')
    if any('runtime' in line for line in flags):
        raise RuntimeError('A copia continuou com hardened runtime; o agente nao funcionaria.')


def mapping_data(stems=False):
    path = HERE / MAP_NAME
    data = path.read_bytes()
    if digest(data) != MAPPING_SHA256:
        raise ValueError('Mapeamento ausente ou alterado; nao sera instalado.')
    return stems_mapping(data) if stems else data


def inspect_app(app):
    info = app / 'Contents' / 'Info.plist'
    with info.open('rb') as stream:
        plist = plistlib.load(stream)
    if plist.get('CFBundleIdentifier') != 'com.pioneerdj.rekordboxdj':
        raise ValueError('O aplicativo selecionado nao e o rekordbox esperado.')
    if plist.get('CFBundleShortVersionString') != VERSION:
        raise ValueError(f'Versao esperada: {VERSION}; encontrada: {plist.get("CFBundleShortVersionString")}')
    executable = plist.get('CFBundleExecutable')
    if executable != 'rekordbox':
        raise ValueError('Nome de executavel inesperado.')
    return app / 'Contents' / 'MacOS' / executable


def existing_user_maps():
    # Caminhos conhecidos; nao varrer outras pastas ou bibliotecas do usuario.
    home = Path.home()
    bases = [home / 'Library' / 'Pioneer' / 'rekordbox6',
             home / 'Library' / 'Application Support' / 'Pioneer' / 'rekordbox6']
    return [base / 'MidiMappings' / MAP_NAME for base in bases
            if (base / 'MidiMappings' / MAP_NAME).is_file()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=DEFAULT_APP,
                        help='Caminho do rekordbox.app original')
    parser.add_argument('--check', action='store_true',
                        help='Verificar compatibilidade sem modificar arquivos')
    parser.add_argument('--stems', action='store_true',
                        help='Criar copia separada com pads de stems experimentais')
    parser.add_argument('--completo', action='store_true',
                        help='Criar copia separada com as trocas de mapeamento do perfil Windows')
    parser.add_argument('--integrado', action='store_true',
                        help='Criar a copia com o agente REV1 embutido: FX no estilo Serato, MASTER CUE, '
                             'jogs 3/4, SYNC e ganho do master, sem comandos depois de instalar')
    parser.add_argument('--gadget', type=Path,
                        help='Arquivo ' + GADGET_NAME + ' ja baixado (perfil integrado)')
    parser.add_argument('--baixar-gadget', action='store_true',
                        help='Permitir baixar o Frida Gadget de github.com/frida (19 MB)')
    parser.add_argument('--ganho-master', type=float, metavar='DB',
                        help='Ganho extra do master no perfil integrado, 0 a 12 dB (padrao 12)')
    args = parser.parse_args(argv)
    if sum((args.stems, args.completo, args.integrado)) > 1:
        raise ValueError('Use somente um entre --stems, --completo e --integrado.')
    if sys.platform != 'darwin':
        raise RuntimeError('Execute este instalador em um Mac com macOS.')
    if subprocess.run(['/usr/bin/pgrep', '-x', 'rekordbox'], capture_output=True).returncode == 0:
        raise RuntimeError('Feche o rekordbox antes de instalar ou verificar.')
    app = args.app.expanduser().resolve(strict=True)
    executable = inspect_app(app)
    original = executable.read_bytes()
    patched = patch_binary(original)
    mapping = mapping_data(stems=args.stems)
    destination = (STEMS_DESTINATION if args.stems else COMPLETE_DESTINATION if args.completo
                   else INTEGRATED_DESTINATION if args.integrado else DESTINATION)
    print('Build Intel 6.8.5.0002 e mapeamento: verificados.')
    gadget = script = None
    if args.completo or args.integrado:
        known = known_functions(original)
        mapping, applied, skipped = complete_mapping(mapping, known)
        for item in applied:
            print(f'Perfil completo, aplicado: {item}')
        for item in skipped:
            print(f'Perfil completo, NAO aplicado: {item}')
    if args.integrado:
        mapping, config, applied, skipped = agent_mapping(mapping, known | object_names(original, AGENT_NAMES))
        for item in applied:
            print(f'Perfil integrado, aplicado: {item}')
        for item in skipped:
            print(f'Perfil integrado, NAO aplicado: {item}')
        config['masterBoostDb'] = master_boost_db(args.ganho_master)
        config['version'] = agent_version()
        print('Perfil integrado: jogs dos decks 3 e 4 e ganho do master de +%g dB.' % config['masterBoostDb'])
        script = agent_script(config)
        patched = agent_executable(patched)
        if args.check and not any(item.is_file() for item in gadget_candidates(args.gadget)):
            print('Frida Gadget: ainda nao baixado (19 MB, de github.com/frida).')
        else:
            if not args.check and destination.exists():
                raise FileExistsError(f'Destino ja existe; nao sera sobrescrito: {destination}')
            gadget = gadget_library(gadget_archive(args.gadget, download=args.baixar_gadget))
            print('Frida Gadget 16.5.9 (Intel): verificado.')
    overrides = existing_user_maps()
    for item in overrides:
        print(f'Mapeamento anterior a preservar: {item}')
    if args.check:
        print('Verificacao concluida; nenhum arquivo foi alterado.')
        return
    if destination.exists():
        raise FileExistsError(f'Destino ja existe; nao sera sobrescrito: {destination}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix='.rev1-install-', dir=str(destination.parent)))
    staged_app = staging_root / destination.name
    changed_overrides = []
    installed = False
    try:
        print('Copiando aplicativo; o original sera preservado...')
        subprocess.run(['/usr/bin/ditto', str(app), str(staged_app)], check=True)
        staged_exe = inspect_app(staged_app)
        if digest(staged_exe.read_bytes()) != ORIGINAL_SHA256:
            raise ValueError('A copia do executavel nao corresponde ao original.')
        staged_exe.write_bytes(patched)
        resource_dir = staged_app / 'Contents' / 'Resources' / 'MidiMappings'
        if not resource_dir.is_dir():
            raise RuntimeError('Pasta de mapeamentos nao encontrada na copia.')
        (resource_dir / MAP_NAME).write_bytes(mapping)
        if args.integrado:
            folder = staged_app.joinpath(*GADGET_FOLDER)
            folder.mkdir()
            (folder / 'FridaGadget.dylib').write_bytes(gadget)
            (folder / 'FridaGadget.dylib').chmod(0o755)
            (folder / 'FridaGadget.config').write_bytes(gadget_config())
            (folder / 'rev1-agent.js').write_bytes(script)
        print('Assinando localmente a copia do aplicativo...')
        if args.integrado:
            sign_integrated(staged_app, staging_root)
        else:
            sign_app(staged_app)
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(staged_app)], check=True)
        # codesign atualiza a assinatura embutida do Mach-O; o hash completo
        # pode mudar, mas as tres alteracoes de codigo/dados devem permanecer.
        signed = staged_exe.read_bytes()
        if signed[NAME_OFFSET:NAME_OFFSET + 9] != b'DDJ-REV1\0':
            raise RuntimeError('Nome REV1 nao encontrado apos a assinatura.')
        if any(signed[offset - 5:offset + 6] != bytes.fromhex('554889e5b83f0000005dc3')
               for offset in PID_OFFSETS):
            raise RuntimeError('Uma instrucao PID mudou apos a assinatura.')
        if args.integrado and GADGET_LOAD_PATH not in macho.dylib_names(signed):
            raise RuntimeError('A carga do agente sumiu apos a assinatura.')
        # Sempre preservar os mapas pessoais existentes antes de qualquer substituicao.
        for old in overrides:
            if old.read_bytes() == mapping:
                continue
            backup = old.with_name(old.name + '.before-rev1-' + str(time.time_ns()) + '.backup')
            with backup.open('xb') as stream:
                stream.write(old.read_bytes())
            changed_overrides.append((old, backup))
            old.write_bytes(mapping)
            print(f'Backup do mapeamento anterior: {backup}')
        os.rename(staged_app, destination)
        installed = True
        print(f'Instalado: {destination}')
        print('Abra a COPIA instalada, com a REV1 conectada.')
        if args.integrado:
            print('O agente REV1 abre junto com essa copia; nenhum comando e necessario depois.')
            print(f'Registro do agente a cada abertura: {AGENT_LOG}')
        print('Instalacao experimental: o funcionamento no Mac ainda precisa ser testado.')
    finally:
        if not installed:
            for old, backup in reversed(changed_overrides):
                try:
                    old.write_bytes(backup.read_bytes())
                except OSError as exc:
                    print(f'Falha ao restaurar {old}; backup preservado em {backup}: {exc}', file=sys.stderr)
        shutil.rmtree(staging_root, ignore_errors=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
