import struct
import unittest

import macho


def segment(name, sections):
    body = b''
    for sect, size, offset in sections:
        body += struct.pack('<16s16sQQIIIIIII4x', sect, name, 0x100000000 + offset, size, offset, 0, 0, 0, 0, 0, 0)
    head = struct.pack('<II16sQQQQiiII', macho.LC_SEGMENT_64, 72 + len(body), name,
                       0x100000000, 0x4000, 0, 0x4000, 7, 5, len(sections), 0)
    return head + body


def dylib(path, cmd=macho.LC_LOAD_DYLIB):
    name = path.encode() + b'\0'
    size = (24 + len(name) + 7) & ~7
    return (struct.pack('<IIIIII', cmd, size, 24, 2, 0, 0) + name).ljust(size, b'\0')


def image(commands, first_section=0x1000, total=0x2000, cputype=macho.CPU_TYPE_X86_64):
    blob = b''.join(commands)
    header = struct.pack('<IiiIIIII', macho.MH_MAGIC_64, cputype, 3, 2, len(commands), len(blob), 0, 0)
    out = bytearray(total)
    out[:len(header) + len(blob)] = header + blob
    out[first_section:first_section + 4] = b'\x55\x48\x89\xe5'
    return bytes(out)


def base_commands(first_section=0x1000):
    return [segment(b'__TEXT', [(b'__text', 0x100, first_section), (b'__bss', 0x40, 0)]),
            dylib('/usr/lib/libSystem.B.dylib'),
            dylib('@rpath/QtCore.framework/Versions/5/QtCore', 0x80000018)]


class AddLoadDylibTests(unittest.TestCase):
    def test_appends_command_without_moving_content(self):
        original = image(base_commands())
        path = '@executable_path/../Resources/REV1/FridaGadget.dylib'
        patched = macho.add_load_dylib(original, path)
        self.assertEqual(len(patched), len(original))
        self.assertEqual(macho.dylib_names(patched),
                         ['/usr/lib/libSystem.B.dylib', '@rpath/QtCore.framework/Versions/5/QtCore', path])
        ncmds, sizeofcmds = struct.unpack_from('<II', patched, 16)
        old_ncmds, old_size = struct.unpack_from('<II', original, 16)
        self.assertEqual(ncmds, old_ncmds + 1)
        added = sizeofcmds - old_size
        self.assertEqual(added % 8, 0)
        end = macho.HEADER_SIZE + old_size
        self.assertEqual(patched[:16], original[:16])
        self.assertEqual(patched[24:end], original[24:end])
        self.assertEqual(patched[end + added:], original[end + added:])
        cmd, size, name_offset = struct.unpack_from('<III', patched, end)
        self.assertEqual((cmd, size, name_offset), (macho.LC_LOAD_DYLIB, added, 24))
        self.assertEqual(macho.load_commands(patched)[-1], (macho.LC_LOAD_DYLIB, end, added))

    def test_weak_command_lets_the_program_open_without_the_library(self):
        original = image(base_commands())
        patched = macho.add_load_dylib(original, '@executable_path/x.dylib', weak=True)
        self.assertEqual(macho.load_commands(patched)[-1][0], macho.LC_LOAD_WEAK_DYLIB)
        self.assertEqual(macho.dylib_names(patched)[-1], '@executable_path/x.dylib')
        strong = macho.add_load_dylib(original, '@executable_path/x.dylib')
        self.assertEqual(sum(a != b for a, b in zip(patched, strong)), 2)

    def test_refuses_duplicate(self):
        original = image(base_commands())
        patched = macho.add_load_dylib(original, '@executable_path/x.dylib')
        with self.assertRaisesRegex(ValueError, 'ja carrega'):
            macho.add_load_dylib(patched, '@executable_path/x.dylib')

    def test_refuses_when_there_is_no_room(self):
        commands = base_commands(first_section=0x1b0)
        tight = image(commands, first_section=0x1b0)
        self.assertLess(0x1b0 - (macho.HEADER_SIZE + sum(map(len, commands))), 64)
        with self.assertRaisesRegex(ValueError, 'Sem folga'):
            macho.add_load_dylib(tight, '@executable_path/../Resources/REV1/FridaGadget.dylib')

    def test_refuses_when_the_gap_is_not_empty(self):
        original = bytearray(image(base_commands()))
        end = macho.HEADER_SIZE + struct.unpack_from('<I', original, 20)[0]
        original[end + 16] = 1
        with self.assertRaisesRegex(ValueError, 'Sem folga'):
            macho.add_load_dylib(bytes(original), '@executable_path/x.dylib')

    def test_refuses_other_formats(self):
        with self.assertRaisesRegex(ValueError, 'x86-64'):
            macho.add_load_dylib(b'\xca\xfe\xba\xbe' + bytes(64), 'x')
        with self.assertRaisesRegex(ValueError, 'x86-64'):
            macho.add_load_dylib(image(base_commands(), cputype=0x0100000c), 'x')
        with self.assertRaisesRegex(ValueError, 'pequeno'):
            macho.add_load_dylib(b'', 'x')
        broken = bytearray(image(base_commands()))
        struct.pack_into('<I', broken, 20, 0x5000)
        with self.assertRaisesRegex(ValueError, 'maiores'):
            macho.add_load_dylib(bytes(broken), 'x')


class ThinSliceTests(unittest.TestCase):
    def fat(self, slices):
        header = struct.pack('>II', macho.FAT_MAGIC, len(slices))
        offset, body = 0x100, b''
        for cputype, blob in slices:
            header += struct.pack('>iiIII', cputype, 3, offset + len(body), len(blob), 12)
            body += blob
        return header.ljust(0x100, b'\0') + body

    def test_extracts_the_intel_part(self):
        intel = image(base_commands())
        arm = image(base_commands(), cputype=0x0100000c)
        self.assertEqual(macho.thin_slice(self.fat([(0x0100000c, arm), (macho.CPU_TYPE_X86_64, intel)])), intel)
        self.assertEqual(macho.thin_slice(intel), intel)

    def test_refuses_what_is_not_intel(self):
        arm = image(base_commands(), cputype=0x0100000c)
        with self.assertRaisesRegex(ValueError, 'nao tem a arquitetura'):
            macho.thin_slice(self.fat([(0x0100000c, arm)]))
        with self.assertRaisesRegex(ValueError, 'nao e um Mach-O'):
            macho.thin_slice(arm)
        with self.assertRaisesRegex(ValueError, 'nao e um Mach-O'):
            macho.thin_slice(b'texto qualquer')
        truncated = self.fat([(macho.CPU_TYPE_X86_64, image(base_commands()))])[:0x400]
        with self.assertRaisesRegex(ValueError, 'fora do arquivo'):
            macho.thin_slice(truncated)
        with self.assertRaisesRegex(ValueError, 'inconsistente'):
            macho.thin_slice(struct.pack('>II', macho.FAT_MAGIC, 4000) + bytes(64))


if __name__ == '__main__':
    unittest.main()
