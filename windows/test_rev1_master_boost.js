/* Simulacao offline do ganho extra do master (sem rekordbox nem Frida). */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('rev1_master_boost.js', 'utf8');
const base = 0x140000000n, K = Math.fround(1.7782794 / 32767);
const K_RVA = 0x54b8e4c, ONE_RVA = 0x54b9608, MUL = 0x2de66ec, MOV = 0x2de66f6;

function run(db, tweak) {
  const memory = new Map(), hooks = new Map(), sent = [], immediate = [], intervals = [], patches = [], allocs = [];
  class Pointer {
    constructor(value) { this.value = BigInt(value); }
    add(n) { return new Pointer(this.value + BigInt(n)); }
    sub(other) { return new Pointer(this.value - (other instanceof Pointer ? other.value : BigInt(other))); }
    equals(other) { return this.value === other.value; }
    isNull() { return this.value === 0n; }
    toInt32() { return Number(BigInt.asIntN(32, this.value)); }
    toString() { return '0x' + this.value.toString(16); }
    readPointer() { return new Pointer(memory.get(this.value) || 0n); }
    readU8() { return Number(memory.get(this.value) || 0); }
    readS32() { return Number(memory.get(this.value) || 0); }
    readFloat() { return Number(memory.get(this.value) || 0); }
    writeFloat(value) { memory.set(this.value, Math.fround(value)); }
    writeS32(value) { memory.set(this.value, value); }
  }
  const ptr = x => x instanceof Pointer ? x : new Pointer(x);
  const at = rva => new Pointer(base + BigInt(rva));
  const instruction = (rva, opcode, target) => {
    opcode.forEach((byte, i) => memory.set(at(rva + i).value, byte));
    memory.set(at(rva + 4).value, target - (rva + 8));
  };
  instruction(MUL, [0xc5, 0xfa, 0x59, 0x0d], K_RVA);
  instruction(MOV, [0xc5, 0xfa, 0x10, 0x0d], ONE_RVA);
  memory.set(at(K_RVA).value, K);
  memory.set(at(ONE_RVA).value, 1);
  if (tweak) tweak(memory, at);
  const page = new Pointer(base - 0x20000n);   // a primeira tentativa (base - 64 KiB) esta ocupada
  const kernel32 = {getExportByName(name) { assert.equal(name, 'VirtualAlloc'); return new Pointer(0x77n); }};
  const sandbox = {
    Process: {getModuleByName: name => name === 'kernel32.dll' ? kernel32 : {base: ptr(base)}},
    NativeFunction: function () {
      return function (address, size, type, protection) {
        allocs.push([address.value, size, type, protection]);
        return address.equals(page) ? page : new Pointer(0n);
      };
    },
    Memory: {
      patchCode(address, size, apply) { patches.push([address.value, size]); apply(address); },
    },
    Interceptor: {attach(address, callbacks) {
      hooks.set(address.value, callbacks);
      return {detach() { hooks.delete(address.value); }};
    }},
    ptr, send(text) { sent.push(String(text)); },
    setImmediate: fn => immediate.push(fn),
    setInterval: fn => intervals.push(fn),
  };
  if (db !== undefined) sandbox.REV1_MASTER_BOOST_DB = db;
  sandbox.globalThis = sandbox;
  vm.runInNewContext(source, sandbox);
  const constant = rva => at(rva + 8).add(at(rva + 4).readS32()).readFloat();
  return {memory, hooks, sent, immediate, intervals, patches, allocs, at, page, constant, Pointer};
}
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) <= expected * 1e-6, actual + ' != ' + expected);

// +6 dB: as duas leituras passam a usar copias privadas multiplicadas por 1,995.
let r = run(6);
assert.deepEqual(r.patches, [[r.at(MUL + 4).value, 4], [r.at(MOV + 4).value, 4]]);
near(r.constant(MUL), K * Math.pow(10, 6 / 20));
near(r.constant(MOV), Math.pow(10, 6 / 20));
assert.equal(r.at(K_RVA).readFloat(), K);          // constantes originais intocadas
assert.equal(r.at(ONE_RVA).readFloat(), 1);
assert.equal(r.sent[0], 'Master: ganho extra de +6 dB aplicado');
// A pagina vem do Windows (nao do Frida), logo abaixo do modulo, pulando enderecos ocupados.
assert.deepEqual(r.allocs, [[base - 0x10000n, 0x1000, 0x3000, 4], [base - 0x20000n, 0x1000, 0x3000, 4]]);
assert.ok(r.at(MUL + 8).add(r.at(MUL + 4).readS32()).equals(r.page));
assert.ok(r.at(MOV + 8).add(r.at(MOV + 4).readS32()).equals(r.page.add(4)));

// Sem ganho (0, ausente ou invalido) nada e alterado.
for (const off of [0, undefined, -3, 'abc']) {
  r = run(off);
  assert.deepEqual(r.patches, []);
  assert.equal(r.constant(MUL), K);
  assert.deepEqual(r.sent, ['Master: ganho extra desligado']);
}

// Codigo ou constante diferentes do build testado: recusa sem alterar nem alocar nada.
r = run(6, (memory, at) => memory.set(at(MOV + 2).value, 0x11));
assert.deepEqual(r.patches, []);
assert.equal(r.constant(MUL), K);
assert.match(r.sent[0], /^Master: ganho extra NAO aplicado: codigo inesperado em 0x2de66f6/);
r = run(6, (memory, at) => memory.set(at(K_RVA).value, K * 2));
assert.deepEqual(r.patches, []);
assert.match(r.sent[0], /NAO aplicado: constante inesperada em 0x2de66ec/);
assert.deepEqual(r.allocs, []);

// Registro do nivel: captura o objeto verificado, solta o hook e so registra valor estavel.
r = run(6);
const object = new r.Pointer(0x9000), other = new r.Pointer(0xa000);
const processHook = () => r.hooks.get(r.at(0x2de6690).value);
processHook().onEnter([other]);                     // objeto de outra classe e ignorado
assert.equal(r.immediate.length, 0);
r.memory.set(object.value, r.at(0x54b5e88).value);
r.memory.set(object.add(0x20).value, 512);
r.memory.set(object.add(0x30).value, 1);
processHook().onEnter([object]);
r.immediate.shift()();
assert.equal(processHook(), undefined);
const tick = () => r.intervals[0]();
tick();
assert.equal(r.sent.length, 1);                     // primeira leitura ainda nao e estavel
tick(); tick();
assert.deepEqual(r.sent.slice(1), ['Master: nivel no motor valor=512 de 1023, curva do knob ativa=1']);
r.memory.set(object.add(0x20).value, 1023);
tick(); tick();
assert.equal(r.sent[2], 'Master: nivel no motor valor=1023 de 1023, curva do knob ativa=1');
r.memory.set(object.value, 0n);                     // objeto destruido: volta a procurar
tick();
assert.notEqual(processHook(), undefined);
assert.equal(r.sent.length, 3);

console.log('Master: ganho extra, recusas e registro do nivel passaram.');
