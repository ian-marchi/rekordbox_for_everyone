#!/usr/bin/env python3
"""Diagnostico somente de leitura da instalacao experimental."""
from pathlib import Path
import platform
import subprocess
import sys

import install
import preparar_diagnostico


def command(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None


def rekordbox_processes(ps_output):
    """(pid, caminho) dos processos do rekordbox e do rekordboxAgent numa saida de ps."""
    found = []
    for line in ps_output.splitlines():
        pid, _, path = line.strip().partition(' ')
        if pid.isdigit() and Path(path.strip()).name.lower().startswith('rekordbox'):
            found.append((int(pid), path.strip()))
    return found


def describe_agent(app):
    """O rekordboxAgent embutido na copia e a assinatura dele."""
    agents = sorted(app.glob('Contents/**/rekordboxAgent.app'))
    if not agents:
        print('  rekordboxAgent embutido: nao encontrado')
    for agent in agents:
        signed = command(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(agent)])
        print('  rekordboxAgent embutido:', agent.relative_to(app),
              '| assinatura valida:', 'sim' if signed and signed.returncode == 0 else 'nao')
        if signed and signed.returncode != 0:
            print('    codesign:', signed.stderr.strip()[:300])
    quarantine = command(['/usr/bin/xattr', '-p', 'com.apple.quarantine', str(app)])
    print('  Marca de quarentena do macOS:', 'sim' if quarantine and quarantine.returncode == 0 else 'nao')


def describe_integrated(app, binary):
    """Agente REV1 embutido: carga no executavel, arquivos e modo da assinatura."""
    import macho
    try:
        loaded = install.GADGET_LOAD_PATH in macho.dylib_names(binary)
    except ValueError as exc:
        loaded = False
        print('  Executavel ilegivel:', exc)
    print('  Executavel carrega o agente:', 'sim' if loaded else 'nao')
    folder = app.joinpath(*install.GADGET_FOLDER)
    for name in ('FridaGadget.dylib', 'FridaGadget.config', 'rev1-agent.js'):
        item = folder / name
        print(f'  {name}:', f'{item.stat().st_size} bytes' if item.is_file() else 'AUSENTE')
    gadget = folder / 'FridaGadget.dylib'
    if gadget.is_file():
        signed = command(['/usr/bin/codesign', '--verify', '--strict', str(gadget)])
        print('  Assinatura do Frida Gadget valida:', 'sim' if signed and signed.returncode == 0 else 'nao')
    script = folder / 'rev1-agent.js'
    if script.is_file():
        first = script.read_text(encoding='utf-8', errors='replace').split('\n', 1)[0]
        print('  Configuracao do agente:', first[:200])
    details = command(['/usr/bin/codesign', '-d', '--verbose=4', str(app)])
    flags = [line.strip() for line in (details.stderr if details else '').splitlines() if 'flags=' in line]
    print('  Modo da assinatura:', flags[0] if flags else 'indisponivel')


def agent_log(path=None, limit=120):
    """Ultimas linhas do registro que o agente grava a cada abertura da copia integrada."""
    path = install.AGENT_LOG if path is None else path
    if not path.is_file():
        print('Registro do agente REV1: nao existe (a copia integrada ainda nao abriu com o agente)')
        return
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    print(f'Registro do agente REV1 ({path}): {len(lines)} linhas; ultimas {min(limit, len(lines))}:')
    for line in lines[-limit:]:
        print('  ' + line)


def process_summary(ps_output, user, limit=8):
    """(total, do usuario, [(nome, quantidade)] mais numerosos) de uma saida de ps -axo user=,comm=."""
    total, mine, names = 0, 0, {}
    for line in ps_output.splitlines():
        owner, _, path = line.strip().partition(' ')
        if not owner:
            continue
        total += 1
        mine += owner == user
        name = Path(path.strip()).name or '?'
        names[name] = names.get(name, 0) + 1
    top = sorted(names.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return total, mine, top


def describe_processes():
    """Quantos processos existem e qual e o limite: o Mac recusa novos quando ele e atingido."""
    limits = command(['/usr/sbin/sysctl', '-n', 'kern.maxproc', 'kern.maxprocperuid'])
    values = limits.stdout.split() if limits and limits.returncode == 0 else []
    print('Limite de processos do Mac (total / por usuario):', ' / '.join(values) or 'indisponivel')
    listing = command(['/bin/ps', '-axo', 'user=,comm='])
    if not listing or listing.returncode != 0:
        print('Processos abertos: indisponivel')
        return
    import getpass
    total, mine, top = process_summary(listing.stdout, getpass.getuser())
    print(f'Processos abertos agora: {total} (deste usuario: {mine})')
    print('  mais numerosos:', ', '.join(f'{name} x{count}' for name, count in top))


def main():
    if sys.platform != 'darwin':
        raise RuntimeError('Execute no Mac.')
    model = command(['/usr/sbin/sysctl', '-n', 'hw.model'])
    print('Modelo:', model.stdout.strip() if model and model.returncode == 0 else 'indisponivel')
    print('macOS:', platform.mac_ver()[0], '| arquitetura:', platform.machine())
    print('Python:', platform.python_version())
    for label, app in [('Original', install.DEFAULT_APP), ('Copia REV1', install.DESTINATION),
                       ('Copia Stems', install.STEMS_DESTINATION),
                       ('Copia Completo', install.COMPLETE_DESTINATION),
                       ('Copia Integrado', install.INTEGRATED_DESTINATION),
                       ('Copia Diagnostico', preparar_diagnostico.DESTINATION)]:
        print(f'{label}:', 'encontrado' if app.is_dir() else 'nao encontrado')
        if not app.is_dir():
            continue
        try:
            exe = install.inspect_app(app)
            binary = exe.read_bytes()
            print('  Build esperado:', 'sim')
            if label == 'Original':
                print('  Hash original compativel:', 'sim' if install.digest(binary) == install.ORIGINAL_SHA256 else 'nao')
                known = install.known_functions(binary)
                wanted = sorted({new.decode() for _, new, _, _ in install.COMPLETE_REMAPS.values()})
                print('  Funcoes de mapeamento declaradas pelo executavel:', len(known))
                print('  Do perfil completo, presentes:', ', '.join(n for n in wanted if n.encode() in known) or 'nenhuma')
                print('  Do perfil completo, ausentes:', ', '.join(n for n in wanted if n.encode() not in known) or 'nenhuma')
                print('  Funcoes FX momentaneas (FXn-mOnMomentary) no executavel:',
                      'sim' if b'\0FX1-1OnMomentary\0' in binary else 'nao')
            else:
                name_ok = binary[install.NAME_OFFSET:install.NAME_OFFSET + 9] == b'DDJ-REV1\0'
                pid_ok = all(binary[o-5:o+6] == bytes.fromhex('554889e5b83f0000005dc3') for o in install.PID_OFFSETS)
                print('  Alteracoes esperadas:', 'sim' if name_ok and pid_ok else 'nao')
                signed = command(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)])
                print('  Assinatura local valida:', 'sim' if signed and signed.returncode == 0 else 'nao')
                if label == 'Copia Integrado':
                    describe_integrated(app, binary)
            describe_agent(app)
        except (OSError, ValueError) as exc:
            print('  Erro ao inspecionar:', exc)
    usb = command(['/usr/sbin/ioreg', '-p', 'IOUSB', '-l'])
    print('REV1 visivel na arvore USB:', 'sim' if usb and 'DDJ-REV1' in usb.stdout else 'nao identificada')
    print('Mapeamentos pessoais existentes:', len(install.existing_user_maps()))
    listing = command(['/bin/ps', '-axo', 'pid=,comm='])
    running = rekordbox_processes(listing.stdout) if listing and listing.returncode == 0 else []
    print('Processos do rekordbox abertos agora:', len(running))
    for pid, path in running:
        print(f'  {pid} {path}')
    describe_processes()
    agent_log()


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
