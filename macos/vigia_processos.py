#!/usr/bin/env python3
"""Vigia a quantidade de processos enquanto uma copia do rekordbox e testada.

Em 18/12/2026 abrir a copia integrada levou o Mac a "fork: Resource temporarily
unavailable": o limite de processos foi atingido. Este vigia fica rodando durante o
teste, anota quantos processos existem e, se as copias do executavel do aplicativo se
acumularem, encerra os processos desse aplicativo antes de o Mac travar.

Ele nao cria processos para trabalhar (usa a libproc do macOS), entao continua
funcionando mesmo com a tabela de processos cheia. Somente processos cujo executavel
esta dentro do aplicativo informado sao encerrados.
"""
import argparse
import collections
import ctypes
import os
import signal
import sys
import time

COPY_LIMIT = 12       # copias do executavel principal alem da primeira
CAPACITY = 16384
SIGKILL = 9          # numero fixo no macOS; o modulo signal do Windows nao tem o nome


class ProcessTable:
    """Lista de processos pela libproc, sem criar processos."""

    def __init__(self):
        self.lib = ctypes.CDLL('/usr/lib/libproc.dylib')
        self.lib.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lib.proc_listallpids.restype = ctypes.c_int
        self.lib.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        self.lib.proc_pidpath.restype = ctypes.c_int
        self.pids = (ctypes.c_int * CAPACITY)()
        self.text = ctypes.create_string_buffer(4096)

    def snapshot(self):
        """[(pid, caminho do executavel ou '')] de todos os processos."""
        count = self.lib.proc_listallpids(self.pids, ctypes.sizeof(self.pids))
        found = []
        for index in range(max(0, min(count, CAPACITY))):
            pid = self.pids[index]
            if pid <= 0:
                continue
            size = self.lib.proc_pidpath(pid, self.text, len(self.text))
            found.append((pid, self.text.raw[:size].decode('utf-8', 'replace') if size > 0 else ''))
        return found


def app_processes(processes, app):
    """Processos cujo executavel esta dentro do aplicativo."""
    prefix = app.rstrip('/') + '/'
    return [(pid, path) for pid, path in processes if path.startswith(prefix)]


def main_copies(processes, app):
    """Pids que usam o executavel principal do aplicativo."""
    executable = app.rstrip('/') + '/Contents/MacOS/rekordbox'
    return [pid for pid, path in processes if path == executable]


def census(processes, limit=12):
    """Nomes de executavel mais numerosos: [(nome, quantidade)]."""
    names = collections.Counter(os.path.basename(path) or '(sem caminho)' for _, path in processes)
    return sorted(names.items(), key=lambda item: (-item[1], item[0]))[:limit]


def should_stop(copies, limit=COPY_LIMIT):
    """Mais de uma copia e normal (banco de dados interno); um acumulo nao e."""
    return len(copies) > limit + 1


def describe(pairs):
    return ', '.join('%s x%d' % pair for pair in pairs)


def watch(table, app, seconds, interval, out, kill=os.kill, sleep=time.sleep, running=lambda: True):
    start = table.snapshot()
    baseline, peak, peak_census, last = len(start), len(start), census(start), None
    stopped = 0
    try:
        maximum = os.sysconf('SC_CHILD_MAX')
    except (AttributeError, ValueError, OSError):
        maximum = -1
    out('Vigia de processos: %d processos agora; limite por usuario: %s.' % (baseline, maximum if maximum > 0 else 'desconhecido'))
    out('  mais numerosos: ' + describe(peak_census))
    deadline = time.time() + seconds
    while running() and time.time() < deadline:
        sleep(interval)
        processes = table.snapshot()
        copies, inside = main_copies(processes, app), app_processes(processes, app)
        if len(processes) > peak:
            peak, peak_census = len(processes), census(processes)
        state = (len(copies), len(inside))
        if state != last:
            last = state
            out('Vigia: %d processos no Mac; do aplicativo: %d; copias do executavel principal: %d'
                % (len(processes), len(inside), len(copies)))
        if should_stop(copies):
            out('Vigia: PROTECAO ACIONADA - %d copias do rekordbox acumuladas. Encerrando os %d processos do aplicativo.'
                % (len(copies), len(inside)))
            for pid, _ in inside:
                try:
                    kill(pid, SIGKILL)
                    stopped += 1
                except OSError:
                    pass
            last = None
    final = table.snapshot()
    out('Vigia, resumo: inicio %d processos, pico %d, agora %d; processos encerrados pela protecao: %d.'
        % (baseline, peak, len(final), stopped))
    out('  mais numerosos no pico: ' + describe(peak_census))
    left = app_processes(final, app)
    out('  processos do aplicativo ainda abertos: %d%s'
        % (len(left), ''.join('\n    %d %s' % item for item in left[:20])))
    return stopped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', help='Caminho do aplicativo vigiado')
    parser.add_argument('--segundos', type=int, default=3600)
    parser.add_argument('--intervalo', type=float, default=1.0)
    args = parser.parse_args(argv)
    if sys.platform != 'darwin':
        raise RuntimeError('Execute no Mac.')
    state = {'running': True}

    def stop(*_):
        state['running'] = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    def out(text):
        print(text, flush=True)
    watch(ProcessTable(), os.path.abspath(os.path.expanduser(args.app)), args.segundos, args.intervalo, out,
          running=lambda: state['running'])


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        print('ERRO: %s' % exc, file=sys.stderr)
        sys.exit(1)
