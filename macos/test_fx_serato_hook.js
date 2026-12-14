/* Simula o Frida, o rekordbox e o CoreMIDI para exercitar fx_serato_hook.js fora do Mac. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = ['../windows/rev1_fx_cue_state.js', 'fx_profile.js', 'fx_serato_hook.js']
  .map(name => fs.readFileSync(path.join(__dirname, name), 'utf8')).join('\n');

function world(options) {
  const memory = new Map();
  let next = 0x700000000000n;
  class Pointer {
    constructor(value) { this.value = BigInt(value); }
    add(n) { return new Pointer(this.value + BigInt(n)); }
    isNull() { return this.value === 0n; }
    equals(other) { return this.value === other.value; }
    toString() { return '0x' + this.value.toString(16); }
    readU8() { return memory.get(this.value) || 0; }
    writeU8(byte) { memory.set(this.value, byte & 0xff); return this; }
    readInt(size) {
      let value = 0n;
      for (let i = size - 1; i >= 0; i--) value = (value << 8n) | BigInt(this.add(i).readU8());
      return value;
    }
    writeInt(size, value) {
      for (let i = 0; i < size; i++) this.add(i).writeU8(Number((BigInt(value) >> BigInt(8 * i)) & 0xffn));
      return this;
    }
    readS32() { return Number(BigInt.asIntN(32, this.readInt(4))); }
    readU32() { return Number(this.readInt(4)); }
    writeU32(value) { return this.writeInt(4, value); }
    readPointer() { return new Pointer(this.readInt(8)); }
    writePointer(pointer) { return this.writeInt(8, pointer.value); }
    readUtf8String() {
      const bytes = [];
      for (let p = this; p.readU8() !== 0; p = p.add(1)) bytes.push(p.readU8());
      return Buffer.from(bytes).toString('utf8');
    }
    writeUtf8String(text) {
      const bytes = Buffer.from(text + '\0', 'utf8');
      bytes.forEach((byte, i) => this.add(i).writeU8(byte));
      return this;
    }
  }
  const alloc = size => { const p = new Pointer(next); next += BigInt(size + 32); return p; };
  const text = value => alloc(value.length * 4 + 1).writeUtf8String(value);

  const base = new Pointer(0x100000000n), hooks = new Map(), natives = new Map(), exportsByName = new Map();
  const logs = [], sent = [], handled = [];
  let scriptRunning = false;
  const moduleFor = name => ({
    base,
    getExportByName(symbol) {
      const key = name + '!' + symbol;
      if (scriptRunning && options.missing === symbol) throw new Error('unable to find export ' + symbol);
      if (!exportsByName.has(key)) exportsByName.set(key, alloc(16));
      return exportsByName.get(key);
    },
  });
  const native = (module, symbol, fn) => natives.set(moduleFor(module).getExportByName(symbol).toString(), fn);

  // CoreMIDI e CoreFoundation simulados.
  const strings = new Map(), packets = new Map();
  const cfString = value => { const p = alloc(8); strings.set(p.toString(), value); return p; };
  for (const property of ['kMIDIPropertyDisplayName', 'kMIDIPropertyName']) {
    moduleFor('CoreMIDI').getExportByName(property).writePointer(cfString(property));
  }
  const destinations = options.destinations || [];
  native('CoreFoundation', 'CFStringCreateWithCString', (allocator, cstr) => cfString(cstr.readUtf8String()));
  native('CoreFoundation', 'CFStringGetCString', (value, buffer) => {
    buffer.writeUtf8String(strings.get(value.toString()));
    return 1;
  });
  native('CoreFoundation', 'CFRelease', () => {});
  native('CoreMIDI', 'MIDIClientCreate', (name, proc, ref, out) => { out.writeU32(11); return 0; });
  native('CoreMIDI', 'MIDIOutputPortCreate', (client, name, out) => {
    assert.equal(client, 11);
    out.writeU32(22);
    return 0;
  });
  native('CoreMIDI', 'MIDIGetNumberOfDestinations', () => destinations.length);
  native('CoreMIDI', 'MIDIGetDestination', index => 100 + index);
  native('CoreMIDI', 'MIDIObjectGetStringProperty', (endpoint, property, out) => {
    const names = destinations[endpoint - 100];
    const value = names[strings.get(property.toString())];
    if (value === undefined) return -10835;
    out.writePointer(cfString(value));
    return 0;
  });
  native('CoreMIDI', 'MIDIPacketListInit', list => { packets.set(list.toString(), []); return list.add(4); });
  native('CoreMIDI', 'MIDIPacketListAdd', (list, size, packet, time, count, data) => {
    assert.equal(count, 3);
    packets.get(list.toString()).push([data.readU8(), data.add(1).readU8(), data.add(2).readU8()]);
    return packet.add(16);
  });
  native('CoreMIDI', 'MIDISend', (port, destination, list) => {
    if (options.sendError) return options.sendError;
    sent.push({port, destination, messages: packets.get(list.toString())});
    return 0;
  });

  // Objetos do rekordbox: dispositivo com nome e mensagem MIDI de 3 bytes.
  const message = alloc(0x40), inputDevice = alloc(0x200), outputDevice = alloc(0x200);
  message.add(0x10).writeU32(3);
  const bytes = options.allocated ? alloc(8) : message.add(0x14);
  if (options.allocated) message.add(8).writePointer(bytes);
  inputDevice.add(8).writePointer(text(options.deviceName || 'DDJ-REV1'));
  outputDevice.add(0x160).writePointer(text(options.deviceName || 'DDJ-REV1'));
  const current = () => [bytes.readU8(), bytes.add(1).readU8(), bytes.add(2).readU8()];
  const put = m => m.forEach((byte, i) => bytes.add(i).writeU8(byte));
  const inputArgs = () => [alloc(8), inputDevice, message, new Pointer(4), new Pointer(5), new Pointer(6)];

  // Chamada reentrante do manipulador de entrada: o rekordbox processa a mensagem atual
  // e o Interceptor dispara de novo; o adaptador nao pode reagir a propria reentrega.
  natives.set(base.add(0x150dd60).toString(), (...args) => {
    assert.equal(args.length, 6);
    assert.ok(args[1].equals(inputDevice) && args[2].equals(message));
    const before = current(), context = {threadId: 7};
    hooks.get(0x150dd60).onEnter.call(context, args);
    assert.deepEqual(current(), before);
    handled.push(before);
    hooks.get(0x150dd60).onLeave.call(context);
  });

  const sandbox = {
    Process: {getModuleByName: moduleFor},
    NativeFunction: function (address) {
      const fn = natives.get(address.toString());
      assert.ok(fn, 'funcao nativa inesperada');
      return fn;
    },
    Interceptor: {attach(address, callbacks) { hooks.set(Number(address.value - base.value), callbacks); }},
    Memory: {alloc, allocUtf8String: text},
    ptr: value => new Pointer(value),
    NULL: new Pointer(0),
    uint64: value => value,
    send: value => logs.push(value),
  };
  sandbox.globalThis = sandbox;
  scriptRunning = true;
  vm.runInNewContext(source, sandbox);

  // O que o rekordbox processaria para uma mensagem recebida da controladora.
  function receive(m, threadId) {
    handled.length = 0;
    put(m);
    const context = {threadId: threadId || 7};
    hooks.get(0x150dd60).onEnter.call(context, inputArgs());
    handled.push(current());
    hooks.get(0x150dd60).onLeave.call(context);
    assert.deepEqual(current(), m, 'a mensagem original deve ser restaurada');
    return handled.slice();
  }
  // O valor que a REV1 recebe para um LED enviado pelo rekordbox.
  function led(m) {
    put(m);
    const context = {threadId: 9};
    hooks.get(0x1bdecc0).onEnter.call(context, [outputDevice, message]);
    const delivered = current();
    hooks.get(0x1bdecc0).onLeave.call(context);
    assert.deepEqual(current(), m, 'o LED original deve ser restaurado');
    return delivered[2];
  }
  return {receive, led, logs, sent, message};
}

const rev1 = {kMIDIPropertyDisplayName: 'DDJ-REV1', kMIDIPropertyName: 'DDJ-REV1'};
const other = {kMIDIPropertyDisplayName: 'IAC Bus 1', kMIDIPropertyName: 'Bus 1'};
const swallowed = status => [status, 0x7f, 0];

// Selecionar: nada chega ao rekordbox e o LED vai direto para a REV1.
let w = world({destinations: [other, rev1]});
assert.deepEqual(w.logs, ['FX: adaptador estilo Serato carregado']);
assert.deepEqual(w.receive([0x94, 0x70, 127]), [swallowed(0x94)]);
assert.deepEqual(w.sent, []);
assert.deepEqual(w.receive([0x94, 0x70, 0]), [swallowed(0x94)]);
assert.deepEqual(w.sent, [{port: 22, destination: 101, messages: [[0x94, 0x70, 127], [0x94, 0x71, 0], [0x94, 0x72, 0]]}]);
assert.ok(w.logs.includes('FX: botoes e alavancas da REV1 chegando ao adaptador'));
assert.ok(w.logs.includes('FX: LEDs de selecao serao enviados a REV1 pelo CoreMIDI'));
assert.ok(w.logs.includes('FX lado 1: selecao=1, alavanca=solta'));

// Alavanca: um toque (aperta e solta) no botao do efeito selecionado, na ordem certa.
assert.deepEqual(w.receive([0x94, 0x50, 127]), [[0x94, 0x70, 127], [0x94, 0x70, 0]]);
assert.deepEqual(w.receive([0x94, 0x50, 0]), [[0x94, 0x70, 127], [0x94, 0x70, 0]]);
assert.ok(w.logs.includes('FX lado 1: selecao=1, alavanca=puxada -> liga FX1'));
assert.ok(w.logs.includes('FX lado 1: selecao=1, alavanca=solta -> desliga FX1'));

// Tres efeitos juntos: seis mensagens, cinco reentregues e a ultima na chamada original.
w.receive([0x95, 0x70, 127]);
w.receive([0x95, 0x71, 127]);
w.receive([0x95, 0x72, 127]);
w.receive([0x95, 0x71, 0]);
w.receive([0x95, 0x70, 0]);
assert.deepEqual(w.receive([0x95, 0x72, 0]), [swallowed(0x95)]);
assert.deepEqual(w.sent[w.sent.length - 1].messages, [[0x95, 0x70, 127], [0x95, 0x71, 127], [0x95, 0x72, 127]]);
assert.deepEqual(w.receive([0x95, 0x50, 127]),
  [[0x95, 0x70, 127], [0x95, 0x70, 0], [0x95, 0x71, 127], [0x95, 0x71, 0], [0x95, 0x72, 127], [0x95, 0x72, 0]]);

// LED que o rekordbox envia para um botao FX: a REV1 recebe a selecao, nao o efeito ligado.
assert.equal(w.led([0x94, 0x70, 0]), 127);
assert.equal(w.led([0x94, 0x71, 127]), 0);
assert.equal(w.led([0x95, 0x72, 127]), 127);
assert.equal(w.led([0x94, 0x50, 127]), 127);  // LED da alavanca: intocado
assert.equal(w.led([0x97, 0x30, 127]), 127);  // pads: intocados
assert.ok(w.logs.includes('FX: rekordbox enviou LED 94 70 00; a REV1 recebe valor 127'));

// Outros controles da REV1 passam sem alteracao.
for (const m of [[0x94, 0x06, 127], [0x90, 0x0b, 127], [0xb4, 0x02, 64], [0x96, 0x63, 127], [0x93, 0x70, 127]]) {
  assert.deepEqual(w.receive(m), [m]);
}
// Mensagem com tamanho diferente de 3 bytes: intocada.
w.message.add(0x10).writeU32(2);
assert.deepEqual(w.receive([0x94, 0x70, 127]), [[0x94, 0x70, 127]]);

// Bytes em memoria alocada fora do objeto da mensagem.
w = world({destinations: [rev1], allocated: true});
w.receive([0x94, 0x71, 127]);
w.receive([0x94, 0x71, 0]);
assert.deepEqual(w.receive([0x94, 0x50, 127]), [[0x94, 0x71, 127], [0x94, 0x71, 0]]);

// Outra controladora com os mesmos codigos: nada muda.
w = world({destinations: [rev1], deviceName: 'DDJ-FLX4'});
assert.deepEqual(w.receive([0x94, 0x70, 127]), [[0x94, 0x70, 127]]);
assert.equal(w.led([0x94, 0x70, 0]), 0);
assert.deepEqual(w.sent, []);

// Sem a saida MIDI da REV1 no CoreMIDI: os efeitos continuam e o aviso sai uma vez so.
w = world({destinations: [other]});
w.receive([0x94, 0x70, 127]);
w.receive([0x94, 0x70, 0]);
w.receive([0x94, 0x71, 127]);
w.receive([0x94, 0x71, 0]);
assert.deepEqual(w.receive([0x94, 0x50, 127]), [[0x94, 0x71, 127], [0x94, 0x71, 0]]);
assert.deepEqual(w.logs.filter(line => line.startsWith('FX: LED de selecao nao enviado')),
  ['FX: LED de selecao nao enviado: saida MIDI DDJ-REV1 nao encontrada (saidas: IAC Bus 1)']);

// CoreMIDI sem um simbolo esperado: desiste dos LEDs sem afetar os efeitos.
w = world({destinations: [rev1], missing: 'MIDISend'});
w.receive([0x95, 0x70, 127]);
w.receive([0x95, 0x70, 0]);
w.receive([0x95, 0x70, 127]);
w.receive([0x95, 0x70, 0]);
assert.equal(w.logs.filter(line => line.startsWith('FX: LED de selecao nao enviado')).length, 1);
assert.deepEqual(w.sent, []);

// Falha no envio: procura a REV1 de novo no proximo toque.
w = world({destinations: [rev1], sendError: -10832});
w.receive([0x94, 0x70, 127]);
w.receive([0x94, 0x70, 0]);
assert.ok(w.logs.includes('FX: LED de selecao nao enviado: MIDISend=-10832'));
console.log('FX estilo Serato (adaptador MIDI simulado): testes passaram.');
