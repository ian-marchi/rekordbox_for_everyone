/* Logica do agente REV1 do Mac (sem Frida): FX no estilo Serato, SYNC, BEAT e fone. */
const assert = require('node:assert/strict');
const {createRev1FxCueState} = require('../windows/rev1_fx_cue_state.js');
const {createRev1MacCore} = require('./rev1_agent_core.js');

const DEAD = side => [0x94 + side, 0x7f, 0];
const make = options => createRev1MacCore(createRev1FxCueState, options || {sync: true, beats: true});
function tap(core, side, slot) {
  const down = core.input(0x94 + side, 0x70 + slot, 0x7f, 0);
  const up = core.input(0x94 + side, 0x70 + slot, 0, 10);
  return {down, up};
}

// Apertar FX1 so seleciona: o LED acende e o rekordbox nao recebe nada que ligue o efeito.
{
  const core = make();
  const {down, up} = tap(core, 0, 0);
  assert.deepEqual(down.replace, DEAD(0));
  assert.deepEqual(down.inject, []);
  assert.deepEqual(down.leds, []);
  assert.deepEqual(down.schedule, {side: 0, generation: 1});
  assert.deepEqual(up.replace, DEAD(0));
  assert.deepEqual(up.inject, []);
  assert.deepEqual(up.leds, [[0x94, 0x70, 0x7f], [0x94, 0x71, 0], [0x94, 0x72, 0]]);
  assert.match(up.log, /selecao=1, alavanca=solta$/);

  // A alavanca liga o que esta selecionado e, ao soltar, desliga.
  const on = core.input(0x94, 0x50, 0x7f, 20);
  assert.deepEqual(on.replace, [0x94, 0x74, 0x7f]);
  assert.deepEqual(on.inject, []);
  assert.match(on.log, /alavanca=puxada -> liga FX1$/);
  const off = core.input(0x94, 0x50, 0, 30);
  assert.deepEqual(off.replace, [0x94, 0x74, 0]);
  assert.match(off.log, /alavanca=solta -> desliga FX1$/);
}

// Com o FX1 ligado, apertar o 2 desliga o 1 e liga o 2; apertar o 2 de novo desliga tudo.
{
  const core = make();
  tap(core, 0, 0);
  core.input(0x94, 0x50, 0x7f, 20);
  const second = tap(core, 0, 1);
  assert.deepEqual(second.down.replace, DEAD(0));
  assert.deepEqual(second.up.replace, [0x94, 0x74, 0]);
  assert.deepEqual(second.up.inject, [[0x94, 0x75, 0x7f]]);
  assert.deepEqual(second.up.leds, [[0x94, 0x70, 0], [0x94, 0x71, 0x7f], [0x94, 0x72, 0]]);
  const again = tap(core, 0, 1);
  assert.deepEqual(again.up.replace, [0x94, 0x75, 0]);
  assert.deepEqual(again.up.inject, []);
  assert.deepEqual(again.up.leds, [[0x94, 0x70, 0], [0x94, 0x71, 0], [0x94, 0x72, 0]]);
  assert.match(again.up.log, /selecao=nenhuma/);
  // Sem selecao, a alavanca nao liga nada.
  assert.deepEqual(core.input(0x94, 0x50, 0, 40).replace, DEAD(0));
  assert.deepEqual(core.input(0x94, 0x50, 0x7f, 50).replace, DEAD(0));
}

// Dois botoes apertados juntos selecionam os dois; a alavanca liga os dois (lado 2).
{
  const core = make();
  core.input(0x95, 0x70, 0x7f, 0);
  core.input(0x95, 0x72, 0x7f, 5);
  core.input(0x95, 0x70, 0, 30);
  const up = core.input(0x95, 0x72, 0, 35);
  assert.deepEqual(up.leds, [[0x95, 0x70, 0x7f], [0x95, 0x71, 0], [0x95, 0x72, 0x7f]]);
  assert.match(up.log, /FX lado 2: selecao=1\+3/);
  const on = core.input(0x95, 0x50, 0x7f, 40);
  assert.deepEqual(on.replace, [0x95, 0x74, 0x7f]);
  assert.deepEqual(on.inject, [[0x95, 0x76, 0x7f]]);
  // O outro lado nao foi tocado.
  assert.deepEqual(core.input(0x94, 0x50, 0x7f, 50).replace, DEAD(0));
}

// Botao mantido apertado: a selecao vale depois de 80 ms, sem esperar soltar.
{
  const core = make();
  core.input(0x94, 0x50, 0x7f, 0);
  const down = core.input(0x94, 0x71, 0x7f, 10);
  assert.deepEqual(down.schedule, {side: 0, generation: 1});
  const flushed = core.flush(0, 1);
  assert.deepEqual(flushed.inject, [[0x94, 0x75, 0x7f]]);
  assert.deepEqual(flushed.leds, [[0x94, 0x70, 0], [0x94, 0x71, 0x7f], [0x94, 0x72, 0]]);
  // Ao soltar depois, nada muda; um aviso atrasado de outra geracao tambem nao.
  assert.deepEqual(core.input(0x94, 0x71, 0, 200).replace, DEAD(0));
  assert.deepEqual(core.flush(0, 1), {inject: [], leds: [], log: null});
}

// LED do botao FX enviado pelo rekordbox: a REV1 mostra a selecao, nao o efeito ligado.
{
  const core = make();
  assert.equal(core.output(0x94, 0x70, 0x7f, 0).value, 0);
  assert.equal(core.output(0x94, 0x70, 0, 0).value, null);
  tap(core, 0, 0);
  assert.equal(core.output(0x94, 0x70, 0, 0).value, 0x7f);
  const report = core.output(0x94, 0x70, 0x7f, 0);
  assert.equal(report.value, null);
  assert.match(report.log, /informou FX1 do lado 1 LIGADO \(94 70 7f\)/);
  assert.deepEqual(core.output(0x90, 0x0b, 0x7f, 0), {value: null, log: null});
}

// SYNC no estilo Serato: SYNC so liga, SHIFT+SYNC so desliga; o estado vem do LED.
{
  const core = make();
  const on = core.input(0x91, 0x58, 0x7f, 1000);
  assert.deepEqual(on.replace, [0x91, 0x58, 0x7f]);
  assert.match(on.log, /SYNC deck 2: SYNC -> liga/);
  assert.deepEqual(core.input(0x91, 0x58, 0, 1010).replace, [0x91, 0x58, 0]);
  // desligado: SHIFT+SYNC nao faz nada
  assert.deepEqual(core.input(0x91, 0x5c, 0x7f, 1020).replace, [0x91, 0x7f, 0]);
  assert.deepEqual(core.input(0x91, 0x5c, 0, 1030).replace, [0x91, 0x7f, 0]);
  // o rekordbox acendeu o LED: SYNC nao desliga, SHIFT+SYNC desliga
  core.output(0x91, 0x58, 0x7f, 2000);
  const again = core.input(0x91, 0x58, 0x7f, 5000);
  assert.deepEqual(again.replace, [0x91, 0x7f, 0]);
  assert.match(again.log, /sem mudanca/);
  assert.deepEqual(core.input(0x91, 0x58, 0, 5010).replace, [0x91, 0x7f, 0]);
  const off = core.input(0x91, 0x5c, 0x7f, 5020);
  assert.deepEqual(off.replace, [0x91, 0x58, 0x7f]);
  assert.match(off.log, /SHIFT\+SYNC -> desliga/);
  assert.deepEqual(core.input(0x91, 0x5c, 0, 5030).replace, [0x91, 0x58, 0]);
  // com a opcao desligada o SYNC segue como o rekordbox faz
  assert.equal(make({sync: false, beats: true}).input(0x91, 0x58, 0x7f, 0), null);
}

// BEAT: o botao da REV1 muda o efeito 1; os efeitos 2 e 3 acompanham.
{
  const core = make();
  assert.deepEqual(core.input(0x94, 0x06, 0x7f, 0),
                   {replace: null, inject: [[0x94, 0x7a, 0x7f], [0x94, 0x7b, 0x7f]], leds: [], log: null, schedule: null});
  assert.deepEqual(core.input(0x95, 0x07, 0, 0).inject, [[0x95, 0x7c, 0], [0x95, 0x7d, 0]]);
  assert.equal(make({sync: true, beats: false}).input(0x94, 0x06, 0x7f, 0), null);
}

// O resto nao e assunto do agente: PLAY, CUE de fone, MASTER CUE, Level/Depth, jogs.
{
  const core = make();
  for (const message of [[0x90, 0x0b, 0x7f], [0x90, 0x54, 0x7f], [0x96, 0x63, 0x7f], [0xb4, 0x02, 0x40],
                         [0xb0, 0x22, 0x41], [0x94, 0x74, 0x7f], [0x94, 0x63, 0x7f], [0x97, 0x30, 0x7f]]) {
    assert.equal(core.input(message[0], message[1], message[2], 0), null);
  }
}

// Tudo desligado ao identificar a REV1, e a posicao do fone igual a do Windows.
{
  const core = make();
  assert.deepEqual(core.reset(), [[0x94, 0x74, 0], [0x94, 0x75, 0], [0x94, 0x76, 0],
                                  [0x95, 0x74, 0], [0x95, 0x75, 0], [0x95, 0x76, 0]]);
  assert.equal(core.mix(false, 0), 0);
  assert.equal(core.mix(false, 3), 0);
  assert.equal(core.mix(true, 0), 255);
  assert.equal(core.mix(true, 2), 128);
}

console.log('rev1_agent_core: ok');
