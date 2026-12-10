/* Offline simulation of the Frida hook's object capture and mixer writes. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {createRev1FxCueState} = require('./rev1_fx_cue_state');

const hooks = new Map(), immediate = [], timers = [], sent = [];
const memory = new Map();
const base = 0x100000000n;
class Pointer {
  constructor(value) { this.value = BigInt(value); }
  add(n) { return new Pointer(this.value + BigInt(n)); }
  equals(other) { return this.value === other.value; }
  isNull() { return this.value === 0n; }
  toUInt32() { return Number(this.value & 0xffffffffn); }
  toInt32() { return this.toUInt32() | 0; }
  toString() { return '0x' + this.value.toString(16); }
  readPointer() { return new Pointer(memory.get(this.value) || 0n); }
  readU8() { return Number(memory.get(this.value) || 0); }
  readU32() { return Number(memory.get(this.value) || 0); }
  readFloat() { return Number(memory.get(this.value) || 0); }
  writeFloat(value) { memory.set(this.value, value); }
  readUtf16String() { return 'DDJ-REV1'; }
}
const ptr = x => x instanceof Pointer ? x : new Pointer(x);
const abs = offset => base + BigInt(offset);
const rbBase = ptr(base);
const fnIds = {midiInGetDevCapsW: 1n, midiOutGetDevCapsW: 2n, midiOutShortMsg: 3n};
const fakeWinmm = {getExportByName: name => ptr(fnIds[name])};
function NativeFunction() { return () => 0; }
const Interceptor = {attach(address, callbacks) {
  const key = address.value;
  hooks.set(key, callbacks);
  return {detach() { hooks.delete(key); }};
}};
const sandbox = {
  Process: {getModuleByName: name => name === 'rekordbox.exe' ? {base: rbBase} : fakeWinmm},
  Interceptor, NativeFunction, Memory: {alloc: () => ptr(0x7000)}, ptr,
  createRev1FxCueState, send(text) { sent.push(String(text)); },
  setImmediate: fn => immediate.push(fn),
  setTimeout: fn => { timers.push(fn); return fn; },
  clearTimeout: fn => { const i = timers.indexOf(fn); if (i >= 0) timers.splice(i, 1); },
};
sandbox.globalThis = sandbox;
vm.runInNewContext(fs.readFileSync('rev1_fx_cue_hook.js', 'utf8'), sandbox);
const runImmediate = () => { while (immediate.length) immediate.shift()(); };
const runTimers = () => { while (timers.length) timers.shift()(); };
const object = ptr(0x8000), mask = ptr(0x9000), outHolder = ptr(0xa000), outHandle = ptr(0xb000);
memory.set(object.value, abs(0x54b5f48));
memory.set(object.add(0x48).value, mask.value);
memory.set(object.add(0x68).value, 1);
memory.set(mask.value, 0);
memory.set(outHolder.value, outHandle.value);

// Capture the verified mixer object once and apply master-only mix.
hooks.get(abs(0x2de7320)).onEnter([object]);
runImmediate(); runTimers();
assert.equal(object.add(0x40).readFloat(), 255);
assert.equal(hooks.has(abs(0x2de7320)), false);

// Register the output handle and simulate a CUE LED update.
hooks.get(abs(0xfbdaa5)).onEnter.call({threadId: 7, context: {rdx: ptr(0), rcx: outHolder}});
hooks.get(abs(0xfbdaab)).onEnter.call({threadId: 7, context: {rax: ptr(0)}});
memory.set(mask.value, 1);
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x7f5490)}});
runTimers();
assert.equal(object.add(0x40).readFloat(), 128);

// A CUE LED of deck 3 or 4 must refresh the mix as well.
memory.set(object.add(0x40).value, -1);
memory.set(mask.value, 4);
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x7f5492)}});
runTimers();
assert.equal(object.add(0x40).readFloat(), 128);
memory.set(object.add(0x40).value, -1);
memory.set(mask.value, 8);
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x7f5493)}});
runTimers();
assert.equal(object.add(0x40).readFloat(), 128);
memory.set(mask.value, 1);

// Disable master, keep the channel selected: cue-only mix.
memory.set(object.add(0x68).value, 0);
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x006396)}});
runTimers();
assert.equal(object.add(0x40).readFloat(), 0);

// A stale or changed object must not be written, and the finder is rearmed.
memory.set(object.value, 0xdeadn);
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x7f6396)}});
runTimers();
assert.equal(object.add(0x40).readFloat(), 0);
assert.equal(hooks.has(abs(0x2de7320)), true);

// Entrada MIDI: SYNC no estilo Serato e aviso unico dos knobs de nivel.
const inHolder = ptr(0xc000), inHandle = ptr(0xd000), instance = ptr(0xe000), stamp = ptr(5);
memory.set(inHolder.value, inHandle.value);
hooks.get(abs(0xfbd1be)).onEnter.call({threadId: 9, context: {rdx: ptr(0), rcx: inHolder}});
hooks.get(abs(0xfbd1c4)).onEnter.call({threadId: 9, context: {rax: ptr(0)}});
const midiIn = data => {
  const args = [inHandle, ptr(0x3c3), instance, ptr(data), stamp];
  hooks.get(abs(0xfbcbd0)).onEnter(args);
  return args[1].toUInt32();
};
sent.length = 0;
// Sync desligado no deck 3: SHIFT+SYNC e suprimido; SYNC segue adiante como toque normal.
assert.equal(midiIn(0x7f5c92), 0);
assert.equal(midiIn(0x005c92), 0);
assert.equal(midiIn(0x7f5892), 0);
assert.deepEqual(sent, ['FX/CUE: SHIFT+SYNC deck 3 -> sem mudanca', 'FX/CUE: SYNC deck 3 -> alterna sync']);
// O rekordbox acende o LED: agora SYNC e suprimido e SHIFT+SYNC alterna.
hooks.get(abs(0xfbde1c)).onEnter.call({context: {rcx: outHandle, rdx: ptr(0x7f5892)}});
midiIn(0x005892);
sent.length = 0;
assert.equal(midiIn(0x7f5892), 0);
midiIn(0x005892);
assert.equal(midiIn(0x7f5c92), 0);
assert.deepEqual(sent, ['FX/CUE: SYNC deck 3 -> sem mudanca', 'FX/CUE: SHIFT+SYNC deck 3 -> alterna sync']);
// Controles nao tratados passam intactos; cada knob de nivel e anunciado uma vez.
sent.length = 0;
assert.equal(midiIn(0x7f0b90), 0x3c3);
assert.equal(midiIn(0x4008b6), 0x3c3);
assert.equal(midiIn(0x4108b6), 0x3c3);
assert.equal(midiIn(0x400db6), 0x3c3);
assert.deepEqual(sent, ['FX/CUE: o knob MASTER LEVEL envia MIDI ao rekordbox',
  'FX/CUE: o knob HEADPHONES LEVEL envia MIDI ao rekordbox']);
console.log('Hook de fone: captura, mistura e protecao contra ponteiro antigo passaram.');
