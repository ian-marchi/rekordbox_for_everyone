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


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print(f'ERRO: {exc}', file=sys.stderr)
        sys.exit(1)
