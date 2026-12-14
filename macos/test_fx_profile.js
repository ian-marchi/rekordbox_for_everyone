const assert = require('node:assert/strict');
const {createRev1FxCueState} = require('../windows/rev1_fx_cue_state');
const {createMacFxProfile} = require('./fx_profile');

const L = 0x94, R = 0x95, LEVER = 0x50;
function tap(profile, status, slots) {
  const events = [];
  for (const slot of slots) events.push(profile.input(status, 0x70 + slot, 127));
  for (const slot of slots) events.push(profile.input(status, 0x70 + slot, 0));
  return events;
}
function leds(profile, status) {
  return [0, 1, 2].map(slot => profile.led(status, 0x70 + slot));
}
const pulse = (status, slot) => [[status, 0x70 + slot, 127], [status, 0x70 + slot, 0]];

let profile = createMacFxProfile(createRev1FxCueState);

// Um toque so seleciona: acende o LED e nada chega ao rekordbox.
let events = tap(profile, L, [0]);
assert.deepEqual(events.map(e => e.toRekordbox), [[], []]);
assert.deepEqual(events[1].leds, [[L, 0x70, 127], [L, 0x71, 0], [L, 0x72, 0]]);
assert.deepEqual(leds(profile, L), [127, 0, 0]);
assert.deepEqual(leds(profile, R), [0, 0, 0]);
assert.match(events[1].log, /lado 1: selecao=1, alavanca=solta$/);

// A alavanca liga o efeito selecionado e, ao voltar, desliga; o LED continua na selecao.
let event = profile.input(L, LEVER, 127);
assert.deepEqual(event.toRekordbox, pulse(L, 0));
assert.match(event.log, /selecao=1, alavanca=puxada -> liga FX1$/);
assert.deepEqual(profile.input(L, LEVER, 127).toRekordbox, []);
event = profile.input(L, LEVER, 0);
assert.deepEqual(event.toRekordbox, pulse(L, 0));
assert.match(event.log, /alavanca=solta -> desliga FX1$/);
assert.deepEqual(leds(profile, L), [127, 0, 0]);

// Com o 1 selecionado, tocar no 2 troca a selecao; tocar no 2 de novo limpa tudo.
tap(profile, L, [1]);
assert.deepEqual(leds(profile, L), [0, 127, 0]);
events = tap(profile, L, [1]);
assert.deepEqual(leds(profile, L), [0, 0, 0]);
assert.match(events[1].log, /selecao=nenhuma/);
assert.deepEqual(profile.input(L, LEVER, 127).toRekordbox, []);
assert.deepEqual(profile.input(L, LEVER, 0).toRekordbox, []);

// Botoes apertados juntos selecionam exatamente aqueles.
tap(profile, L, [0, 2]);
assert.deepEqual(leds(profile, L), [127, 0, 127]);
assert.deepEqual(profile.input(L, LEVER, 127).toRekordbox, [...pulse(L, 0), ...pulse(L, 2)]);

// Com a alavanca puxada, trocar a selecao troca os efeitos ligados na hora.
events = tap(profile, L, [1]);
assert.deepEqual(events[0].toRekordbox, []);
assert.deepEqual(events[1].toRekordbox, [...pulse(L, 0), ...pulse(L, 1), ...pulse(L, 2)]);
assert.match(events[1].log, /selecao=2, alavanca=puxada -> desliga FX1, liga FX2, desliga FX3$/);
events = tap(profile, L, [0, 1, 2]);
assert.deepEqual(events[5].toRekordbox, [...pulse(L, 0), ...pulse(L, 2)]);
assert.deepEqual(profile.input(L, LEVER, 0).toRekordbox, [...pulse(L, 0), ...pulse(L, 1), ...pulse(L, 2)]);

// Puxar a alavanca com o botao ainda apertado ja vale a selecao.
profile = createMacFxProfile(createRev1FxCueState);
assert.deepEqual(profile.input(R, 0x72, 127).toRekordbox, []);
event = profile.input(R, LEVER, 127);
assert.deepEqual(event.toRekordbox, pulse(R, 2));
assert.deepEqual(event.leds, [[R, 0x70, 0], [R, 0x71, 0], [R, 0x72, 127]]);
assert.deepEqual(profile.input(R, 0x72, 0).toRekordbox, []);
// Os lados sao independentes.
assert.deepEqual(leds(profile, L), [0, 0, 0]);
assert.deepEqual(profile.input(L, LEVER, 127).toRekordbox, []);

// Fora dos botoes FX e das alavancas nada e tocado.
for (const [status, control] of [[0x94, 0x06], [0x94, 0x07], [0x96, 0x63], [0x90, 0x58], [0x90, 0x54],
                                 [0xb4, 0x02], [0x97, 0x30], [0x93, 0x70]]) {
  assert.equal(profile.input(status, control, 127), null);
}
assert.equal(profile.led(0x94, 0x50), null);
assert.equal(profile.led(0x97, 0x30), null);
console.log('FX estilo Serato (logica do Mac): testes passaram.');
