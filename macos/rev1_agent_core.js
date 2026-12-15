/* Agente REV1 do Mac: decisoes sobre as mensagens MIDI, sem Frida; requer teste com hardware. */
(function (root) {
  'use strict';
  // Notas usadas pelo agente para falar com o rekordbox; a REV1 nao as envia.
  // 94/95 74-76: FXn-mOnMomentary (7f liga, 00 desliga, sem alternar).
  // 94/95 7a-7d: BEAT dos efeitos 2 e 3 (o botao da REV1 so cobre o efeito 1).
  const FX_ENGINE = 0x74, DEAD_NOTE = 0x7f;

  function hex(message) {
    return message.map(function (byte) { return ('0' + byte.toString(16)).slice(-2); }).join(' ');
  }

  // createState e a maquina do Windows (windows/rev1_fx_cue_state.js): um toque seleciona
  // so aquele efeito, botoes apertados juntos selecionam varios, tocar de novo no unico
  // efeito selecionado limpa a selecao e a alavanca aplica o que estiver selecionado.
  // options: {sync: SYNC no estilo Serato, beats: BEAT em grupo}
  function createRev1MacCore(createState, options) {
    const state = createState();
    const settings = options || {};
    const lever = [false, false];
    let feedbackLogs = 0;

    function isFxButton(status, control) {
      return (status === 0x94 || status === 0x95) && control >= 0x70 && control <= 0x72;
    }
    function isFxLever(status, control) {
      return (status === 0x94 || status === 0x95) && control === 0x50;
    }
    function selection(side) {
      return [0, 1, 2].filter(function (slot) { return state.armedLed(0x94 + side, 0x70 + slot) !== 0; });
    }
    function names(slots) {
      return slots.map(function (slot) { return slot + 1; }).join('+') || 'nenhuma';
    }

    // Traduz o resultado da maquina para o rekordbox: [9x 7s v] vira a nota FXn-mOnMomentary.
    function fxResult(side, before, result) {
      const engine = result.input.map(function (message) {
        return [message[0], FX_ENGINE + (message[1] - 0x70), message[2]];
      });
      const chosen = selection(side);
      const changes = result.input.map(function (message) {
        return (message[2] ? 'liga' : 'desliga') + ' FX' + (message[1] - 0x70 + 1);
      });
      let log = null;
      if (changes.length || names(chosen) !== before) {
        log = 'FX lado ' + (side + 1) + ': selecao=' + names(chosen) +
          ', alavanca=' + (lever[side] ? 'puxada' : 'solta') +
          (changes.length ? ' -> ' + changes.join(', ') : '');
      }
      return {engine: engine, leds: result.output, log: log, schedule: result.scheduleFx || null};
    }

    // Mensagem recebida da REV1. null: nao e assunto do agente, segue como chegou. Senao:
    //   replace: o que o rekordbox recebe no lugar dela (null = segue como chegou)
    //   inject:  mensagens extras a entregar ao rekordbox
    //   leds:    mensagens a enviar a REV1
    //   schedule: {side, generation} para chamar flush() em 80 ms
    function input(status, control, value, now) {
      if (isFxButton(status, control) || isFxLever(status, control)) {
        const side = status - 0x94, before = names(selection(side));
        const result = state.process(status, control, value, now);
        if (control === 0x50) lever[side] = value !== 0;
        const fx = fxResult(side, before, result);
        // A primeira mensagem vai no lugar da original; sem nada a dizer, a original vira
        // uma nota que o mapeamento nao usa (o botao so seleciona).
        return {replace: fx.engine.length ? fx.engine[0] : [status, DEAD_NOTE, 0],
                inject: fx.engine.slice(1), leds: fx.leds, log: fx.log, schedule: fx.schedule};
      }
      if (settings.beats && (status === 0x94 || status === 0x95) && (control === 0x06 || control === 0x07)) {
        const second = control === 0x06 ? 0x7a : 0x7c;
        return {replace: null, inject: [[status, second, value], [status, second + 1, value]],
                leds: [], log: null, schedule: null};
      }
      if (settings.sync && status >= 0x90 && status <= 0x93 && (control === 0x58 || control === 0x5c)) {
        const result = state.process(status, control, value, now);
        const pass = result.input.length ? result.input[0] : null;
        let log = null;
        if (value !== 0) {
          log = 'SYNC deck ' + (status - 0x90 + 1) + ': ' + (control === 0x5c ? 'SHIFT+SYNC' : 'SYNC') +
            (pass ? ' -> ' + (control === 0x5c ? 'desliga' : 'liga') : ' -> sem mudanca');
        }
        return {replace: pass || [status, DEAD_NOTE, 0], inject: [], leds: [], log: log, schedule: null};
      }
      return null;
    }

    // Fim da espera de 80 ms por botoes apertados juntos (o botao continua apertado).
    function flush(side, generation) {
      const before = names(selection(side));
      const fx = fxResult(side, before, state.flushFx(side, generation));
      return {inject: fx.engine, leds: fx.leds, log: fx.log};
    }

    // Mensagem que o rekordbox envia a REV1. Devolve {value, log}: value e o valor que a
    // REV1 deve receber (null = o mesmo). O LED do botao FX mostra a selecao, nao o efeito.
    function output(status, control, value, now) {
      state.observeOutput(status, control, value, now);
      if (!isFxButton(status, control)) return {value: null, log: null};
      const wanted = state.armedLed(status, control);
      let log = null;
      if (feedbackLogs < 40) {
        feedbackLogs++;
        log = 'FX: rekordbox informou FX' + (control - 0x70 + 1) + ' do lado ' + (status - 0x94 + 1) + ' ' +
          (value ? 'LIGADO' : 'desligado') + ' (' + hex([status, control, value]) + ')';
      }
      return {value: wanted === value ? null : wanted, log: log};
    }

    // Tudo desligado: enviado uma vez quando a REV1 e identificada, porque a alavanca
    // solta significa efeito desligado e o rekordbox pode ter aberto com algum ligado.
    function reset() {
      const messages = [];
      for (let side = 0; side < 2; side++) {
        for (let slot = 0; slot < 3; slot++) messages.push([0x94 + side, FX_ENGINE + slot, 0]);
      }
      return messages;
    }

    return {input: input, flush: flush, output: output, reset: reset,
            mix: function (master, cueMask) { return state.engineMixValue(master, cueMask); }};
  }

  root.createRev1MacCore = createRev1MacCore;
  if (typeof module !== 'undefined' && module.exports) module.exports = {createRev1MacCore: createRev1MacCore};
})(globalThis);
