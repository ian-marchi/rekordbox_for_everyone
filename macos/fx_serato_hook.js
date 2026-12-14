/* Experimental: FX no estilo Serato, somente rekordbox 6.8.5 Intel (enderecos conferidos pelo launcher). */
(function () {
  'use strict';
  const base = Process.getModuleByName('rekordbox').base;
  const inputHandler = base.add(0x150dd60), outputHandler = base.add(0x1bdecc0);
  // Os mesmos seis registradores recebidos sao repassados; a funcao usa os que conhece.
  const forward = new NativeFunction(inputHandler, 'void',
    ['pointer', 'pointer', 'pointer', 'pointer', 'pointer', 'pointer']);
  const profile = globalThis.createMacFxProfile(globalThis.createRev1FxCueState);
  const UTF8 = 0x08000100;
  let forwardingThread = null, inputSeen = false, ledLogs = 0;

  function midiBytes(message) {
    if (message.add(0x10).readS32() !== 3) return null;
    const allocated = message.add(8).readPointer();
    return allocated.isNull() ? message.add(0x14) : allocated;
  }
  function isRev1(namePointer) {
    return !namePointer.isNull() && namePointer.readUtf8String().indexOf('DDJ-REV1') !== -1;
  }
  function write(bytes, message) {
    bytes.writeU8(message[0]);
    bytes.add(1).writeU8(message[1]);
    bytes.add(2).writeU8(message[2]);
  }
  function hex(message) {
    return message.map(function (byte) { return ('0' + byte.toString(16)).slice(-2); }).join(' ');
  }

  // LEDs da selecao: enviados direto a REV1 pela API publica CoreMIDI do macOS, porque o
  // rekordbox so manda LED quando o estado dele muda e selecionar nao muda nada nele.
  const ledSender = (function () {
    let api = null, port = 0, destination = 0, failed = false, lastError = null;
    function load() {
      const midi = Process.getModuleByName('CoreMIDI'), cf = Process.getModuleByName('CoreFoundation');
      function fn(module, name, result, args) { return new NativeFunction(module.getExportByName(name), result, args); }
      api = {
        clientCreate: fn(midi, 'MIDIClientCreate', 'int32', ['pointer', 'pointer', 'pointer', 'pointer']),
        outputPortCreate: fn(midi, 'MIDIOutputPortCreate', 'int32', ['uint32', 'pointer', 'pointer']),
        destinationCount: fn(midi, 'MIDIGetNumberOfDestinations', 'ulong', []),
        destinationAt: fn(midi, 'MIDIGetDestination', 'uint32', ['ulong']),
        stringProperty: fn(midi, 'MIDIObjectGetStringProperty', 'int32', ['uint32', 'pointer', 'pointer']),
        packetListInit: fn(midi, 'MIDIPacketListInit', 'pointer', ['pointer']),
        packetListAdd: fn(midi, 'MIDIPacketListAdd', 'pointer',
                          ['pointer', 'ulong', 'pointer', 'uint64', 'ulong', 'pointer']),
        sendPackets: fn(midi, 'MIDISend', 'int32', ['uint32', 'uint32', 'pointer']),
        properties: ['kMIDIPropertyDisplayName', 'kMIDIPropertyName'].map(function (name) {
          return midi.getExportByName(name).readPointer();
        }),
        createString: fn(cf, 'CFStringCreateWithCString', 'pointer', ['pointer', 'pointer', 'uint32']),
        getCString: fn(cf, 'CFStringGetCString', 'uint8', ['pointer', 'pointer', 'long', 'uint32']),
        release: fn(cf, 'CFRelease', 'void', ['pointer']),
      };
      const name = api.createString(NULL, Memory.allocUtf8String('REV1 FX LEDs'), UTF8), out = Memory.alloc(4);
      let code = api.clientCreate(name, NULL, NULL, out);
      if (code !== 0) throw new Error('MIDIClientCreate=' + code);
      const client = out.readU32();
      code = api.outputPortCreate(client, name, out);
      if (code !== 0) throw new Error('MIDIOutputPortCreate=' + code);
      port = out.readU32();
    }
    function endpointNames(endpoint) {
      const names = [], out = Memory.alloc(8), text = Memory.alloc(256);
      for (const property of api.properties) {
        out.writePointer(NULL);
        if (api.stringProperty(endpoint, property, out) !== 0 || out.readPointer().isNull()) continue;
        const value = out.readPointer();
        if (api.getCString(value, text, 256, UTF8) !== 0) names.push(text.readUtf8String());
        api.release(value);
      }
      return names;
    }
    function findDestination() {
      const seen = [], count = Number(api.destinationCount());
      for (let index = 0; index < count; index++) {
        const endpoint = api.destinationAt(index), names = endpointNames(endpoint);
        if (names.some(function (name) { return name.indexOf('DDJ-REV1') !== -1; })) return endpoint;
        seen.push(names[0] || '?');
      }
      throw new Error('saida MIDI DDJ-REV1 nao encontrada (saidas: ' + (seen.join(', ') || 'nenhuma') + ')');
    }
    function deliver(messages) {
      if (failed || !messages.length) return;
      try {
        if (api === null) load();
        if (destination === 0) {
          destination = findDestination();
          send('FX: LEDs de selecao serao enviados a REV1 pelo CoreMIDI');
        }
        const list = Memory.alloc(256), data = Memory.alloc(3);
        let packet = api.packetListInit(list);
        for (const message of messages) {
          write(data, message);
          packet = api.packetListAdd(list, 256, packet, uint64(0), 3, data);
          if (packet.isNull()) throw new Error('MIDIPacketListAdd falhou');
        }
        const code = api.sendPackets(port, destination, list);
        if (code !== 0) {
          destination = 0;  // a REV1 pode ter sido reconectada; procurar de novo no proximo envio
          throw new Error('MIDISend=' + code);
        }
        lastError = null;
      } catch (error) {
        if (port === 0) failed = true;  // CoreMIDI indisponivel: nao insistir a cada toque
        if (error.message !== lastError) {
          lastError = error.message;
          send('FX: LED de selecao nao enviado: ' + error.message);
        }
      }
    }
    return {deliver: deliver};
  })();

  Interceptor.attach(inputHandler, {
    onEnter(args) {
      this.restore = null;
      if (forwardingThread === this.threadId) return;
      let bytes = null, original = null;
      try {
        bytes = midiBytes(args[2]);
        if (bytes === null) return;
        original = [bytes.readU8(), bytes.add(1).readU8(), bytes.add(2).readU8()];
        if (original[0] !== 0x94 && original[0] !== 0x95) return;
        if (original[1] !== 0x50 && (original[1] < 0x70 || original[1] > 0x72)) return;
        if (!isRev1(args[1].add(8).readPointer())) return;
        if (!inputSeen) {
          inputSeen = true;
          send('FX: botoes e alavancas da REV1 chegando ao adaptador');
        }
        const result = profile.input(original[0], original[1], original[2]);
        if (result === null) return;
        this.restore = {bytes: bytes, original: original};
        const messages = result.toRekordbox, registers = [];
        for (let index = 0; index < 6; index++) registers.push(ptr(args[index].toString()));
        // A mensagem original e trocada no lugar: todas menos a ultima sao entregues ja,
        // nesta mesma thread, e a ultima segue na chamada original. Sem nada a entregar,
        // a original vira uma nota que o mapeamento nao usa.
        forwardingThread = this.threadId;
        try {
          for (let index = 0; index + 1 < messages.length; index++) {
            write(bytes, messages[index]);
            forward(registers[0], registers[1], registers[2], registers[3], registers[4], registers[5]);
          }
        } finally { forwardingThread = null; }
        write(bytes, messages.length ? messages[messages.length - 1] : [original[0], 0x7f, 0]);
        if (result.log) send(result.log);
        ledSender.deliver(result.leds);
      } catch (error) {
        if (bytes !== null && original !== null) {
          try { write(bytes, original); } catch (_) {}
        }
        send('FX: erro na entrada MIDI: ' + error);
      }
    },
    onLeave() {
      if (this.restore === null) return;
      try { write(this.restore.bytes, this.restore.original); }
      catch (error) { send('FX: erro restaurando a mensagem: ' + error); }
    }
  });

  Interceptor.attach(outputHandler, {
    onEnter(args) {
      this.restore = null;
      try {
        const bytes = midiBytes(args[1]);
        if (bytes === null) return;
        const status = bytes.readU8(), control = bytes.add(1).readU8();
        const wanted = profile.led(status, control);
        if (wanted === null || !isRev1(args[0].add(0x160).readPointer())) return;
        const value = bytes.add(2).readU8();
        if (ledLogs < 12) {
          ledLogs++;
          send('FX: rekordbox enviou LED ' + hex([status, control, value]) + '; a REV1 recebe valor ' + wanted);
        }
        if (wanted === value) return;
        this.restore = {address: bytes.add(2), value: value};
        this.restore.address.writeU8(wanted);
      } catch (error) { send('FX: erro na saida MIDI: ' + error); }
    },
    onLeave() {
      if (this.restore === null) return;
      try { this.restore.address.writeU8(this.restore.value); }
      catch (error) { send('FX: erro restaurando o LED: ' + error); }
    }
  });
  send('FX: adaptador estilo Serato carregado');
})();
