"""Edicao minima de Mach-O x86-64: acrescentar um comando de carga de biblioteca e
separar a parte x86-64 de um arquivo universal.

Usa somente a folga de zeros entre o fim dos comandos de carga e o primeiro conteudo do
arquivo; nenhum byte de codigo ou dados muda de lugar. A assinatura precisa ser refeita.
"""
import struct

MH_MAGIC_64 = 0xfeedfacf
CPU_TYPE_X86_64 = 0x01000007
LC_SEGMENT_64 = 0x19
LC_LOAD_DYLIB = 0xc
LC_LOAD_WEAK_DYLIB = 0x80000018
FAT_MAGIC = 0xcafebabe
HEADER_SIZE = 32


def load_commands(binary):
    """[(cmd, deslocamento, tamanho)] depois de validar o cabecalho."""
    if len(binary) < HEADER_SIZE:
        raise ValueError('Arquivo pequeno demais para ser um Mach-O.')
    magic, cputype, _, _, ncmds, sizeofcmds = struct.unpack_from('<IiiIII', binary, 0)
    if magic != MH_MAGIC_64 or cputype != CPU_TYPE_X86_64:
        raise ValueError('O executavel nao e um Mach-O x86-64 simples.')
    if HEADER_SIZE + sizeofcmds > len(binary):
        raise ValueError('Comandos de carga maiores que o arquivo.')
    commands, offset = [], HEADER_SIZE
    for _ in range(ncmds):
        if offset + 8 > HEADER_SIZE + sizeofcmds:
            raise ValueError('Comandos de carga inconsistentes.')
        cmd, size = struct.unpack_from('<II', binary, offset)
        if size < 8 or size % 8 or offset + size > HEADER_SIZE + sizeofcmds:
            raise ValueError('Comando de carga com tamanho inesperado.')
        commands.append((cmd, offset, size))
        offset += size
    if offset != HEADER_SIZE + sizeofcmds:
        raise ValueError('Comandos de carga inconsistentes.')
    return commands


def dylib_names(binary):
    """Caminhos de todas as bibliotecas referenciadas por comandos LC_*_DYLIB."""
    names = []
    for cmd, offset, size in load_commands(binary):
        if cmd & 0x7fffffff in (0xc, 0x18, 0x1f, 0x20, 0x23):  # load, weak, reexport, lazy, upward
            start = offset + struct.unpack_from('<I', binary, offset + 8)[0]
            names.append(bytes(binary[start:offset + size]).split(b'\0')[0].decode('utf-8'))
    return names


def first_content_offset(binary):
    """Menor deslocamento de arquivo usado por uma secao com conteudo."""
    lowest = None
    for cmd, offset, _ in load_commands(binary):
        if cmd != LC_SEGMENT_64:
            continue
        for index in range(struct.unpack_from('<I', binary, offset + 64)[0]):
            section = offset + 72 + index * 80
            size = struct.unpack_from('<Q', binary, section + 40)[0]
            position = struct.unpack_from('<I', binary, section + 48)[0]
            if size and position and (lowest is None or position < lowest):
                lowest = position
    if lowest is None:
        raise ValueError('Nenhuma secao com conteudo encontrada.')
    return lowest


def add_load_dylib(binary, path, weak=False):
    """Devolve uma copia de binary que tambem carrega a biblioteca em path.

    Com weak=True o programa continua abrindo se a biblioteca nao for encontrada.
    """
    commands = load_commands(binary)
    if path in dylib_names(binary):
        raise ValueError('O executavel ja carrega ' + path)
    ncmds, sizeofcmds = struct.unpack_from('<II', binary, 16)
    end = HEADER_SIZE + sizeofcmds
    name = path.encode('utf-8') + b'\0'
    size = (24 + len(name) + 7) & ~7
    if end + size > first_content_offset(binary) or any(binary[end:end + size]):
        raise ValueError('Sem folga livre depois dos comandos de carga.')
    command = struct.pack('<IIIIII', LC_LOAD_WEAK_DYLIB if weak else LC_LOAD_DYLIB, size, 24, 2, 0x10000, 0x10000) + name
    out = bytearray(binary)
    out[end:end + size] = command.ljust(size, b'\0')
    struct.pack_into('<II', out, 16, len(commands) + 1, sizeofcmds + size)
    return bytes(out)


def thin_slice(data, cputype=CPU_TYPE_X86_64):
    """Parte de um Mach-O universal para a arquitetura pedida; um Mach-O simples volta igual."""
    if len(data) >= 8 and struct.unpack_from('>I', data, 0)[0] == FAT_MAGIC:
        count = struct.unpack_from('>I', data, 4)[0]
        if count > 16 or 8 + count * 20 > len(data):
            raise ValueError('Cabecalho universal inconsistente.')
        for index in range(count):
            kind, _, offset, size, _ = struct.unpack_from('>iiIII', data, 8 + index * 20)
            if kind == cputype:
                if offset + size > len(data):
                    raise ValueError('Parte da arquitetura fora do arquivo.')
                data = data[offset:offset + size]
                break
        else:
            raise ValueError('O arquivo universal nao tem a arquitetura esperada.')
    if len(data) < HEADER_SIZE or struct.unpack_from('<Ii', data, 0) != (MH_MAGIC_64, cputype):
        raise ValueError('O arquivo nao e um Mach-O da arquitetura esperada.')
    return bytes(data)
