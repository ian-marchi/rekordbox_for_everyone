/* Experimental, limited to the verified rekordbox 6.8.5 Intel MIDI output. */
(function () {
  'use strict';
  const base = Process.getModuleByName('rekordbox').base;
  Interceptor.attach(base.add(0x1bdecc0), {
    onEnter(args) {
      this.byteAddress = null;
      try {
        const name = args[0].add(0x160).readPointer();
        if (name.isNull() || name.readUtf8String() !== 'DDJ-REV1') return;
        const message = args[1];
        if (message.add(0x10).readS32() !== 3) return;
        const allocated = message.add(8).readPointer();
        const bytes = allocated.isNull() ? message.add(0x14) : allocated;
        const original = bytes.add(2).readU8();
        const replacement = rev1StemLed(bytes.readU8(), bytes.add(1).readU8(), original);
        if (replacement === null) return;
        this.byteAddress = bytes.add(2);
        this.original = original;
        this.byteAddress.writeU8(replacement);
      } catch (error) { send({erro: String(error)}); }
    },
    onLeave() {
      if (this.byteAddress !== null) {
        try { this.byteAddress.writeU8(this.original); }
        catch (error) { send({erro: String(error)}); }
      }
    }
  });
  send({estado: 'correcao-led-experimental-ativa'});
})();
