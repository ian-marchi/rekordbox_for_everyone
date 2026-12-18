/* Simula o Frida e os objetos do rekordbox 6.8.5 para exercitar rev1_agent.js fora do Mac. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = ['../windows/rev1_fx_cue_state.js', 'rev1_agent_core.js', 'rev1_agent.js']
  .map(name => fs.readFileSync(path.join(__dirname, name), 'utf8')).join('\n');
const PROLOGUES = {
  0x150e8e0: '554889e541574156534883ec384989f6', 0x150dd60: '554889e54157415641554154534883ec',
  0x1bdecc0: '554889e54157415641554154534881ec', 0xff09d0: '554889e54157415641554154534881ec',
  0xff8820: '554889e553504889fb488d05181e0e03', 0x1a58600: '554889e54157415641554154534883ec',
  0x1a58b90: '554889e54157415653504989ff488d05',
};

function world(options) {
  options = options || {};
  const memory = new Map();
  let next = 0x700000000000n, nearNext = 0x105000000n;
  class Pointer {
    constructor(value) { this.value = BigInt.asUintN(64, BigInt(value)); }
    add(n) { return new Pointer(this.value + BigInt(n)); }
    sub(other) { return new Pointer(this.value - (other instanceof Pointer ? other.value : BigInt(other))); }
    isNull() { return this.value === 0n; }
    equals(other) { return this.value === other.value; }
    toString() { return '0x' + this.value.toString(16); }
    toInt32() { return Number(BigInt.asIntN(32, this.value)); }
    readU8() { return memory.get(this.value) || 0; }
    writeU8(byte) { memory.set(this.value, byte & 0xff); return this; }
    bytes(size) { return Buffer.from(Array.from({length: size}, (_, i) => this.add(i).readU8())); }
    put(buffer) { buffer.forEach((byte, i) => this.add(i).writeU8(byte)); return this; }
    readByteArray(size) { const b = this.bytes(size); return b.buffer.slice(b.byteOffset, b.byteOffset + size); }
    readS32() { return this.bytes(4).readInt32LE(); }
    writeS32(value) { const b = Buffer.alloc(4); b.writeInt32LE(value); return this.put(b); }
    readU32() { return this.bytes(4).readUInt32LE(); }
    writeU32(value) { const b = Buffer.alloc(4); b.writeUInt32LE(value); return this.put(b); }
    readFloat() { return this.bytes(4).readFloatLE(); }
    writeFloat(value) { const b = Buffer.alloc(4); b.writeFloatLE(value); return this.put(b); }
    readDouble() { return this.bytes(8).readDoubleLE(); }
    writeDouble(value) { const b = Buffer.alloc(8); b.writeDoubleLE(value); return this.put(b); }
    readPointer() { return new Pointer(this.bytes(8).readBigUInt64LE()); }
    writePointer(pointer) { const b = Buffer.alloc(8); b.writeBigUInt64LE(pointer.value); return this.put(b); }
    readUtf8String() {
      const bytes = [];
      for (let p = this; p.readU8() !== 0; p = p.add(1)) bytes.push(p.readU8());
      return Buffer.from(bytes).toString('utf8');
    }
  }
  const NULL = new Pointer(0);
  const alloc = (size, near) => {
    if (near) { const p = new Pointer(nearNext); nearNext += BigInt(size + 32); return p; }
    const p = new Pointer(next); next += BigInt(size + 32); return p;
  };
  const text = value => alloc(value.length * 4 + 1).put(Buffer.from(value + '\0', 'utf8'));
  const base = new Pointer(0x100000000n);
  const hooks = new Map(), natives = new Map(), exported = new Map(), files = new Map();
  const timeouts = [], intervals = [], calls = [], patched = [];
  const at = offset => base.add(offset);
  const native = (pointer, fn) => natives.set(pointer.toString(), fn);
  const exportOf = name => { if (!exported.has(name)) exported.set(name, alloc(16)); return exported.get(name); };
  // Objeto com tabela virtual simulada: slot -> funcao
  function object(size, methods) {
    const self = alloc(size), table = alloc(0x200);
    self.writePointer(table);
    for (const slot of Object.keys(methods)) {
      const target = alloc(16);
      table.add(Number(slot)).writePointer(target);
      native(target, methods[slot]);
    }
    return self;
  }

  // Executavel: inicio das funcoes e as duas instrucoes do ganho do master.
  for (const offset of Object.keys(PROLOGUES)) at(Number(offset)).put(Buffer.from(PROLOGUES[offset], 'hex'));
  if (options.otherBuild) at(0x150e8e0).writeU8(0x90);
  at(0x1a55c4c).put(Buffer.from('f30f59050442bf00', 'hex'));
  at(0x1a55c56).put(Buffer.from('f30f1005067f7b00', 'hex'));
  at(0x2649e58).writeFloat(5.42704e-05);
  at(0x220db64).writeFloat(1.0);

  // Importacoes de exit e abort do rekordbox (trecho ff25 + ponteiro em __la_symbol_ptr).
  at(0x2209fc8).put(Buffer.from('ff25f28adc01', 'hex'));
  at(0x2209d94).put(Buffer.from(options.otherExitStub ? 'ff25000000aa' : 'ff25368adc01', 'hex'));
  at(0x3fd2ac0).writePointer(at(0x220c508));
  at(0x3fd27d0).writePointer(at(0x220c2b0));

  // Tabela de processos simulada: pid -> caminho do executavel.
  const OWN_PID = 4242, OWN_PATH = '/Users/teste/Applications/rekordbox REV1 Integrado 6.8.5.app/Contents/MacOS/rekordbox';
  const processes = new Map([[1, '/sbin/launchd'], [OWN_PID, OWN_PATH], [500, '/Applications/Outro.app/Contents/MacOS/Outro']]);
  const state = {pid: OWN_PID, protect: true}, killed = [], protections = [];
  native(exportOf('getpid'), () => state.pid);
  native(exportOf('exit'), () => { throw new Error('exit nao deve ser chamado pelo agente'); });
  native(exportOf('abort'), () => { throw new Error('abort nao deve ser chamado pelo agente'); });
  native(exportOf('proc_listallpids'), (buffer, size) => {
    const list = Array.from(processes.keys());
    assert.ok(size >= list.length * 4);
    list.forEach((pid, i) => buffer.add(i * 4).writeS32(pid));
    return list.length;
  });
  native(exportOf('proc_pidpath'), (pid, buffer, size) => {
    const path = processes.get(pid);
    if (!path) return 0;
    buffer.put(Buffer.from(path + '\0', 'utf8'));
    return Buffer.byteLength(path);
  });
  native(exportOf('kill'), (pid, signal) => { assert.equal(signal, 9); killed.push(pid); processes.delete(pid); return 0; });

  // libc e rekordbox simulados.
  native(exportOf('getenv'), name => (name.readUtf8String() === 'HOME' ? text('/Users/teste') : NULL));
  native(exportOf('rename'), (from, to) => { calls.push(['rename', from.readUtf8String(), to.readUtf8String()]); return 0; });
  native(exportOf('_Znwm'), size => { calls.push(['new', Number(size)]); return alloc(Number(size)); });
  native(at(0x1c27ff0), (out, cstr) => { out.writePointer(text(cstr.readUtf8String())); });
  native(at(0x1c25470), () => { calls.push(['string delete']); });
  const processor = (kind, deck) => object(0x80, {
    0x8: (self, count) => calls.push([kind + ' contagem', deck, count]),
    0x18: (self, vinyl) => calls.push([kind + ' vinil', deck, vinyl]),
  });
  native(at(0x11b22a0), (deck, a, b, type) => { assert.deepEqual([a, b, type], [1.0, 2.1, 3]); return processor('scratch', deck); });
  native(at(0x11b2480), (deck, a, b, c) => { assert.deepEqual([a, b, c], [1, 10, 0]); return processor('busca', deck); });
  native(at(0x13386f0), (self, deck, name, proc) => {
    const table = alloc(0x40), destroy = alloc(16);
    self.writePointer(table);
    table.add(8).writePointer(destroy);
    native(destroy, target => calls.push(['jog apagado', target.toString()]));
    self.add(0xb8).writePointer(proc);
    calls.push(['jog', deck, name.readPointer().readUtf8String(), self.toString()]);
  });

  // Mapa FLX4 com os processadores do deck 1 (cadeia de 3, o ultimo e o scratch com vinil).
  const map = alloc(0x81000);
  map.writePointer(at(0x40da648));
  map.add(0x80a78).writeS32(720);
  const chain = alloc(0x80), scratch = alloc(0x200), firstJog = alloc(0xc0);
  scratch.writePointer(at(0x40ebb78));
  scratch.add(0xf8).writeU8(options.vinyl === false ? 0 : 1);
  chain.add(0x20).writeS32(3);
  chain.add(0x38).writePointer(scratch);
  firstJog.add(0xb8).writePointer(chain);
  map.add(0x80200).writePointer(firstJog);

  // Dispositivo MIDI da REV1: mapa, ajudante de saida e a saida.
  const device = alloc(0x500), helper = alloc(0x300), output = alloc(0x200);
  device.add(0x298).writePointer(map);
  device.add(0x3f0).writePointer(helper);
  helper.add(0x160).writePointer(output);
  const readMessage = message => {
    assert.equal(message.add(0x10).readS32(), 3);
    const allocated = message.add(8).readPointer();
    const data = allocated.isNull() ? message.add(0x14) : allocated;
    return [data.readU8(), data.add(1).readU8(), data.add(2).readU8()];
  };
  const queued = [], ledsSent = [];
  native(at(0x150dd60), (target, input, message) => {
    assert.ok(target.equals(device) && input.isNull());
    queued.push(readMessage(message));
  });
  native(at(0x1bdecc0), (target, message) => {
    assert.ok(target.equals(output));
    // a chamada do agente tambem passa pelo gancho de saida, como no rekordbox de verdade
    const context = {};
    hooks.get(0x1bdecc0).onEnter.call(context, [target, message]);
    ledsSent.push(readMessage(message));
    hooks.get(0x1bdecc0).onLeave.call(context);
  });

  class File {
    constructor(name, mode) { assert.equal(mode, 'w'); this.name = name; files.set(name, ''); }
    write(data) { files.set(this.name, files.get(this.name) + data); }
    flush() {}
  }
  const sandbox = {
    REV1_CONFIG: options.config || {masterBoostDb: 12, version: 'teste'},
    Process: {pageSize: 4096, enumerateModules: () => [{name: options.moduleName || 'rekordbox', base}]},
    Module: {getExportByName(module, name) { assert.equal(module, null); return exportOf(name); }},
    NativeFunction: function (address) {
      const fn = natives.get(address.toString());
      assert.ok(fn, 'funcao nativa inesperada em ' + address);
      return fn;
    },
    Interceptor: {attach(address, callbacks) { hooks.set(Number(address.value - base.value), callbacks); }},
    Memory: {
      alloc(size, near) {
        if (near) { assert.equal(size, 4096); assert.ok(near.near.equals(at(0x1a55c4c))); }
        return alloc(size, Boolean(near));
      },
      allocUtf8String: text,
      patchCode(address, size, apply) { patched.push(Number(address.value - base.value)); apply(address); },
      protect(address, size, protection) { protections.push([address, size, protection]); return state.protect; },
    },
    File, NULL,
    setTimeout: (fn, delay) => { timeouts.push({fn, delay}); return timeouts.length; },
    setInterval: (fn, delay) => { intervals.push({fn, delay}); return intervals.length; },
    console: {log: line => calls.push(['console', line])},
  };
  sandbox.globalThis = sandbox;
  if (options.protect === false) state.protect = false;
  vm.runInNewContext(source, sandbox);

  const log = () => files.get('/Users/teste/Library/Logs/rekordbox-rev1.log') || '';
  // Mensagem que a thread de entrada tira da fila e entrega a DeviceMidi::midiInDataForThread.
  // O que ficar na mensagem depois do gancho e o que o mapa FLX4 e o restante do rekordbox veem.
  function receive(m, allocated) {
    const message = alloc(0x20);
    message.writeDouble(12.5);
    message.add(0x10).writeS32(3);
    const data = allocated ? alloc(8) : message.add(0x14);
    if (allocated) message.add(8).writePointer(data);
    data.put(Buffer.from(m));
    const hook = hooks.get(0x150e8e0);
    assert.equal(hook.onLeave, undefined, 'a troca precisa valer depois da funcao: nada e restaurado');
    hook.onEnter.call({}, [device, message]);
    return readMessage(message);
  }
  // Tudo que o agente enfileirou volta pelo mesmo caminho, como no rekordbox.
  function drain() {
    const seen = [];
    while (queued.length) seen.push(receive(queued.shift()));
    return seen;
  }
  // LED que o rekordbox envia a REV1; devolve o que a REV1 receberia.
  function emit(m) {
    const message = alloc(0x20);
    message.add(0x10).writeS32(3);
    message.add(0x14).put(Buffer.from(m));
    const context = {};
    hooks.get(0x1bdecc0).onEnter.call(context, [output, message]);
    const seen = readMessage(message);
    hooks.get(0x1bdecc0).onLeave.call(context);
    assert.deepEqual(readMessage(message), m);
    return seen;
  }
  return {Pointer, NULL, alloc, at, base, hooks, calls, patched, timeouts, intervals, queued, ledsSent,
          map, device, helper, log, receive, drain, emit, processes, state, killed, protections, exportOf,
          OWN_PID, OWN_PATH};
}

// Carga: todas as partes prontas, registro em arquivo, registro anterior preservado.
{
  const w = world();
  for (const part of ['agente REV1 iniciado (teste)', 'master: +12 dB aplicado', 'fone: pronto', 'jogs: pronto',
                      'midi: pronto (FX no estilo Serato, SYNC, BEAT em grupo)']) {
    assert.ok(w.log().includes(part), part);
  }
  assert.ok(!w.log().includes('ERRO'));
  assert.deepEqual(w.calls.find(call => call[0] === 'rename'),
                   ['rename', '/Users/teste/Library/Logs/rekordbox-rev1.log', '/Users/teste/Library/Logs/rekordbox-rev1.anterior.log']);
  assert.deepEqual(Array.from(w.hooks.keys()).sort((a, b) => a - b),
                   [0xff09d0, 0xff8820, 0x150e8e0, 0x1a58600, 0x1a58b90, 0x1bdecc0]);
}

// Processos: exit e abort do rekordbox passam por um trecho que, numa copia criada por
// fork, encerra direto pelo sistema; no processo principal seguem para a funcao original.
{
  const w = world();
  assert.match(w.log(), /processos: exit e abort protegidos nas copias criadas por fork \(pid principal 4242\)/);
  assert.equal(w.protections.length, 1);
  assert.equal(w.protections[0][2], 'r-x');
  const page = w.protections[0][0];
  const le64 = pointer => { const b = Buffer.alloc(8); b.writeBigUInt64LE(pointer.value); return b.toString('hex'); };
  const pid = Buffer.alloc(4); pid.writeInt32LE(4242);
  const head = real => '5748b8' + le64(w.exportOf('getpid')) + 'ffd05f3d' + pid.toString('hex') + '750c48b8' + le64(real) + 'ffe0';
  const tail = 'b8010000020f050f0b';
  assert.equal(page.bytes(42).toString('hex'), head(w.exportOf('exit')) + tail);
  assert.equal(page.add(64).bytes(47).toString('hex'), head(w.exportOf('abort')) + 'bf86000000' + tail);
  assert.ok(w.at(0x3fd2ac0).readPointer().equals(page));          // exit
  assert.ok(w.at(0x3fd27d0).readPointer().equals(page.add(64)));  // abort
  // o desvio "jne" cai exatamente no inicio do trecho da copia
  assert.equal(page.add(19).readU8(), 0x75);
  assert.equal(page.add(21 + page.add(20).readU8()).readU8(), 0xb8);
  assert.equal(page.add(64 + 21 + page.add(64 + 20).readU8()).readU8(), 0xbf);

  // Vigilancia: anota quando a contagem muda e encerra as copias acima do limite.
  assert.match(w.log(), /processos: 3 no Mac; copias deste rekordbox alem da principal: 0\n/);
  const scan = w.intervals[0].fn;
  assert.equal(w.intervals[0].delay, 5000);
  w.processes.set(6001, w.OWN_PATH);                               // banco de dados interno: normal
  w.processes.set(6002, '/Users/teste/Applications/rekordbox REV1 Integrado 6.8.5.app/Contents/MacOS/rekordboxAgent');
  scan(); scan();
  assert.equal(w.log().match(/alem da principal: 1 \(pids 6001\)/g).length, 1);
  assert.deepEqual(w.killed, []);
  for (let pid = 7000; pid < 7008; pid++) w.processes.set(pid, w.OWN_PATH);
  scan();
  assert.deepEqual(w.killed, [6001, 7000, 7001, 7002, 7003, 7004, 7005, 7006, 7007]);
  assert.match(w.log(), /PROTECAO - 9 copias acumuladas foram encerradas \(total 9\)/);
  assert.ok(w.processes.has(6002) && w.processes.has(500) && w.processes.has(w.OWN_PID));
  scan();
  assert.match(w.log(), /alem da principal: 0\n[^]*alem da principal: 0\n/);
  // dentro de uma copia criada por fork a vigilancia nao faz nada
  for (let pid = 8000; pid < 8020; pid++) w.processes.set(pid, w.OWN_PATH);
  w.state.pid = 9999;
  scan();
  assert.equal(w.killed.length, 9);
  assert.ok(!w.log().includes('ERRO'));

  // Importacao diferente do esperado ou memoria recusada: nada e trocado, fica o aviso.
  for (const options of [{otherExitStub: true}, {protect: false}]) {
    const other = world(options);
    assert.match(other.log(), /processos: ERRO/);
    assert.match(other.log(), /ATENCAO - protecao de saida nao instalada/);
    assert.ok(other.at(0x3fd2ac0).readPointer().equals(other.at(0x220c508)));
    assert.ok(other.at(0x3fd27d0).readPointer().equals(other.at(0x220c2b0)));
    assert.match(other.log(), /midi: pronto/);                     // o restante segue
  }
}

// Outro executavel ou outro modulo: o agente nao toca em nada.
{
  const w = world({otherBuild: true});
  assert.match(w.log(), /funcao em 0x150e8e0 diferente do build 6\.8\.5\.0002/);
  assert.match(w.log(), /nada foi alterado neste rekordbox/);
  assert.equal(w.hooks.size, 0);
  assert.deepEqual(w.patched, []);
  const other = world({moduleName: 'outro'});
  assert.match(other.log(), /modulo principal inesperado: outro/);
  assert.equal(other.hooks.size, 0);
}

// Master: as duas instrucoes passam a ler copias com +12 dB; 0 dB nao altera nada.
{
  const w = world();
  assert.deepEqual(w.patched, [0x1a55c4c + 4, 0x1a55c56 + 4]);
  const gain = Math.pow(10, 12 / 20);
  for (const [site, original] of [[0x1a55c4c, 5.42704e-05], [0x1a55c56, 1.0]]) {
    const code = w.at(site), target = code.add(8).add(code.add(4).readS32());
    assert.ok(Math.abs(target.readFloat() / original - gain) < 1e-5);
    assert.ok(Math.abs(w.at(site === 0x1a55c4c ? 0x2649e58 : 0x220db64).readFloat() - original) < 1e-9);
  }
  const off = world({config: {masterBoostDb: 0}});
  assert.deepEqual(off.patched, []);
  assert.match(off.log(), /master: sem ganho extra/);
  // pedido acima do limite fica em 12 dB
  assert.match(world({config: {masterBoostDb: 40}}).log(), /master: \+12 dB aplicado/);
}

// Fone: a posicao CUE<->MASTER acompanha MASTER CUE e os CUE dos canais.
{
  const w = world();
  const phones = w.alloc(0x100), mask = w.alloc(8), context = {};
  phones.add(0x48).writeFloat(0);
  w.hooks.get(0x1a58600).onEnter.call(context, [phones]);
  phones.add(0x50).writePointer(mask);
  w.hooks.get(0x1a58600).onLeave.call(context);
  assert.deepEqual(w.intervals.map(item => item.delay), [5000, 120]);
  const tick = w.intervals[1].fn, position = () => phones.add(0x48).readFloat();
  tick();
  assert.equal(position(), 0);
  phones.add(0x68).writeU8(1);          // MASTER CUE ligado, nenhum canal em CUE
  tick();
  assert.equal(position(), 255);
  assert.match(w.log(), /fone: MASTER CUE=ligado CUE dos canais=0 posicao=255/);
  mask.writeU32(0b0001);                // CUE do deck 1 junto com o master
  tick();
  assert.equal(position(), 128);
  phones.add(0x48).writeFloat(40);      // algo mexeu na posicao: volta ao lugar
  tick();
  assert.equal(position(), 128);
  phones.add(0x68).writeU8(0);          // so o canal
  tick();
  assert.equal(position(), 0);
  w.hooks.get(0x1a58b90).onEnter.call({}, [phones]);
  phones.add(0x68).writeU8(1);          // objeto destruido: nao e mais tocado
  tick();
  assert.equal(position(), 0);
  assert.ok(!w.log().includes('ERRO'));
}

// Jogs: processadores dos decks 3 e 4 criados como os dos decks 1 e 2, e liberados no fim.
{
  const w = world();
  const context = {};
  w.hooks.get(0xff09d0).onEnter.call(context, [w.map]);
  w.hooks.get(0xff09d0).onLeave.call(context);
  const jogs = w.calls.filter(call => call[0] === 'jog');
  assert.deepEqual(jogs.map(call => call.slice(1, 3)),
                   [[3, '@JogScratch'], [3, '@JogSearch'], [4, '@JogScratch'], [4, '@JogSearch']]);
  assert.deepEqual(w.calls.filter(call => call[0] === 'new'), [['new', 0xc0], ['new', 0xc0], ['new', 0xc0], ['new', 0xc0]]);
  assert.equal(w.calls.filter(call => call[0] === 'string delete').length, 4);
  assert.equal(w.map.add(0x80210).readPointer().toString(), jogs[0][3]);
  assert.equal(w.map.add(0x80230).readPointer().toString(), jogs[1][3]);
  assert.equal(w.map.add(0x80218).readPointer().toString(), jogs[2][3]);
  assert.equal(w.map.add(0x80238).readPointer().toString(), jogs[3][3]);
  assert.deepEqual(w.calls.filter(call => /contagem|vinil/.test(call[0])),
                   [['scratch contagem', 3, 720], ['busca contagem', 3, 720], ['scratch vinil', 3, 1],
                    ['scratch contagem', 4, 720], ['busca contagem', 4, 720], ['scratch vinil', 4, 1]]);
  assert.match(w.log(), /jogs: processadores do deck 4 criados \(vinil=ligado\)/);
  // um segundo construtor sobre o mesmo mapa nao cria de novo
  w.hooks.get(0xff09d0).onEnter.call(context, [w.map]);
  w.hooks.get(0xff09d0).onLeave.call(context);
  assert.equal(w.calls.filter(call => call[0] === 'jog').length, 4);
  // destrutor: os quatro sao apagados e as posicoes zeradas; os dos decks 1 e 2 ficam para o rekordbox
  w.hooks.get(0xff8820).onEnter.call({}, [w.map]);
  assert.deepEqual(w.calls.filter(call => call[0] === 'jog apagado').map(call => call[1]).sort(),
                   jogs.map(call => call[3]).sort());
  for (const offset of [0x80210, 0x80218, 0x80230, 0x80238]) assert.ok(w.map.add(offset).readPointer().isNull());
  assert.ok(!w.map.add(0x80200).readPointer().isNull());
  assert.ok(!w.log().includes('ERRO'));

  // outro tipo de mapa nao e tocado; vinil desligado no deck 1 e copiado
  const other = world({vinyl: false});
  const stranger = other.alloc(0x100);
  stranger.writePointer(other.at(0x1234));
  other.hooks.get(0xff09d0).onEnter.call(context, [stranger]);
  other.hooks.get(0xff09d0).onLeave.call(context);
  assert.equal(other.calls.filter(call => call[0] === 'jog').length, 0);
  other.hooks.get(0xff09d0).onEnter.call(context, [other.map]);
  other.hooks.get(0xff09d0).onLeave.call(context);
  assert.deepEqual(other.calls.filter(call => /vinil/.test(call[0])), [['scratch vinil', 3, 0], ['scratch vinil', 4, 0]]);
}

// MIDI: selecao com LED, alavanca aplica, e a primeira mensagem zera os efeitos.
{
  const w = world();
  assert.deepEqual(w.receive([0x94, 0x70, 0x7f]), [0x94, 0x7f, 0]);   // apertar FX1: o rekordbox nao ve nada util
  assert.match(w.log(), /midi: REV1 identificada/);
  assert.deepEqual(w.queued, [[0x94, 0x74, 0], [0x94, 0x75, 0], [0x94, 0x76, 0], [0x95, 0x74, 0], [0x95, 0x75, 0], [0x95, 0x76, 0]]);
  assert.deepEqual(w.drain(), [[0x94, 0x74, 0], [0x94, 0x75, 0], [0x94, 0x76, 0], [0x95, 0x74, 0], [0x95, 0x75, 0], [0x95, 0x76, 0]]);
  assert.equal(w.timeouts.length, 1);
  assert.equal(w.timeouts[0].delay, 80);
  assert.deepEqual(w.ledsSent, []);
  assert.deepEqual(w.receive([0x94, 0x70, 0]), [0x94, 0x7f, 0]);      // soltar: LED do FX1 aceso
  assert.deepEqual(w.ledsSent, [[0x94, 0x70, 0x7f], [0x94, 0x71, 0], [0x94, 0x72, 0]]);
  w.timeouts[0].fn();                                                 // aviso atrasado: nada muda
  assert.deepEqual(w.queued, []);
  assert.deepEqual(w.receive([0x94, 0x50, 0x7f]), [0x94, 0x74, 0x7f]); // alavanca: liga FX1 de forma explicita
  assert.deepEqual(w.queued, []);
  // o rekordbox acende o LED do FX1 (efeito ligado) e apaga quando desliga: a REV1 segue a selecao
  assert.deepEqual(w.emit([0x94, 0x70, 0x7f]), [0x94, 0x70, 0x7f]);
  assert.deepEqual(w.receive([0x94, 0x50, 0], true), [0x94, 0x74, 0]);
  assert.deepEqual(w.emit([0x94, 0x70, 0]), [0x94, 0x70, 0x7f]);
  assert.deepEqual(w.emit([0x94, 0x71, 0x7f]), [0x94, 0x71, 0]);
  assert.match(w.log(), /FX: rekordbox informou FX1 do lado 1 LIGADO/);
  assert.match(w.log(), /midi: REV1 enviou 94 50 7f -> rekordbox recebe 94 74 7f/);

  // dois efeitos juntos com a alavanca puxada: o primeiro vai no lugar, o segundo pela fila
  w.receive([0x94, 0x50, 0x7f]);
  w.receive([0x94, 0x71, 0x7f]);
  w.receive([0x94, 0x72, 0x7f]);
  w.receive([0x94, 0x71, 0]);
  assert.deepEqual(w.receive([0x94, 0x72, 0]), [0x94, 0x74, 0]);
  assert.deepEqual(w.queued, [[0x94, 0x75, 0x7f], [0x94, 0x76, 0x7f]]);
  assert.deepEqual(w.drain(), [[0x94, 0x75, 0x7f], [0x94, 0x76, 0x7f]]);
  assert.deepEqual(w.ledsSent.slice(-3), [[0x94, 0x70, 0], [0x94, 0x71, 0x7f], [0x94, 0x72, 0x7f]]);

  // botao mantido apertado: depois de 80 ms a selecao vale e vai pela fila
  const before = w.timeouts.length;
  w.receive([0x94, 0x70, 0x7f]);
  w.timeouts[before].fn();
  assert.deepEqual(w.drain(), [[0x94, 0x74, 0x7f], [0x94, 0x75, 0], [0x94, 0x76, 0]]);
  assert.ok(!w.log().includes('ERRO'));
}

// MIDI: SYNC no lugar, BEAT em grupo, e o que nao e do agente passa intacto.
{
  const w = world();
  assert.deepEqual(w.receive([0x90, 0x0b, 0x7f]), [0x90, 0x0b, 0x7f]);
  w.drain();
  assert.deepEqual(w.receive([0x90, 0x58, 0x7f]), [0x90, 0x58, 0x7f]);
  assert.deepEqual(w.receive([0x90, 0x58, 0]), [0x90, 0x58, 0]);
  assert.deepEqual(w.emit([0x90, 0x58, 0x7f]), [0x90, 0x58, 0x7f]);   // LED de SYNC aceso
  assert.deepEqual(w.receive([0x90, 0x58, 0x7f]), [0x90, 0x7f, 0]);   // ja ligado: SYNC nao desliga
  assert.deepEqual(w.receive([0x90, 0x58, 0]), [0x90, 0x7f, 0]);
  assert.deepEqual(w.receive([0x90, 0x5c, 0x7f]), [0x90, 0x58, 0x7f]); // SHIFT+SYNC desliga
  assert.deepEqual(w.receive([0x94, 0x06, 0x7f]), [0x94, 0x06, 0x7f]);
  assert.deepEqual(w.drain(), [[0x94, 0x7a, 0x7f], [0x94, 0x7b, 0x7f]]);
  for (const m of [[0x96, 0x63, 0x7f], [0x90, 0x54, 0x7f], [0xb4, 0x02, 0x33], [0x97, 0x30, 0x7f]]) {
    assert.deepEqual(w.receive(m), m);
  }
  assert.deepEqual(w.queued, []);
  assert.deepEqual(w.ledsSent, []);

  // sem SYNC e sem BEAT na configuracao, essas mensagens passam como chegaram
  const plain = world({config: {sync: false, beats: false}});
  assert.deepEqual(plain.receive([0x90, 0x58, 0x7f]), [0x90, 0x58, 0x7f]);
  plain.drain();
  assert.deepEqual(plain.receive([0x90, 0x5c, 0x7f]), [0x90, 0x5c, 0x7f]);
  assert.deepEqual(plain.receive([0x94, 0x06, 0x7f]), [0x94, 0x06, 0x7f]);
  assert.deepEqual(plain.queued, []);
  assert.match(plain.log(), /midi: pronto \(FX no estilo Serato\)/);
}

// Outro dispositivo MIDI (mapa que nao e o da FLX4) e saida ausente.
{
  const w = world();
  const otherMap = w.alloc(0x100), otherDevice = w.alloc(0x500), message = w.alloc(0x20);
  otherMap.writePointer(w.at(0x1234));
  otherDevice.add(0x298).writePointer(otherMap);
  message.add(0x10).writeS32(3);
  message.add(0x14).put(Buffer.from([0x94, 0x70, 0x7f]));
  w.hooks.get(0x150e8e0).onEnter.call({}, [otherDevice, message]);
  assert.equal(message.add(0x15).readU8(), 0x70);
  assert.ok(!w.log().includes('REV1 identificada'));

  w.device.add(0x3f0).writePointer(w.NULL);
  w.receive([0x94, 0x70, 0x7f]);
  w.receive([0x94, 0x70, 0]);
  assert.match(w.log(), /saida MIDI da REV1 indisponivel/);
  assert.deepEqual(w.ledsSent, []);
  assert.ok(!w.log().includes('ERRO'));
}

console.log('rev1_agent: ok');
