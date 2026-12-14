/* FX no estilo Serato para a REV1 no Mac: logica pura, sem Frida; requer teste com hardware. */
(function (root) {
  'use strict';
  // createState e a maquina do Windows (windows/rev1_fx_cue_state.js). Ela decide a selecao:
  // um toque seleciona so aquele efeito, botoes apertados juntos selecionam varios e
  // tocar de novo no unico efeito selecionado deixa todos desligados.
  function createMacFxProfile(createState) {
    const state = createState();
    const lever = [false, false];
    // O que este adaptador ja ligou no rekordbox. FXn-mOn alterna a cada toque e nao ha
    // como perguntar o estado, entao ele e acompanhado aqui; comeca desligado.
    const engine = [[false, false, false], [false, false, false]];

    function isButton(status, control) {
      return (status === 0x94 || status === 0x95) && control >= 0x70 && control <= 0x72;
    }
    function selection(side) {
      return [0, 1, 2].filter(function (slot) { return state.armedLed(0x94 + side, 0x70 + slot) !== 0; });
    }

    // Botao FX ou alavanca da REV1. Devolve null para qualquer outro controle; senao, as
    // mensagens que o rekordbox deve receber no lugar da original e os LEDs a acender.
    function input(status, control, value) {
      if (!isButton(status, control) && !((status === 0x94 || status === 0x95) && control === 0x50)) return null;
      const side = status - 0x94, before = selection(side).join('+');
      const result = state.process(status, control, value);
      if (control === 0x50) lever[side] = value !== 0;
      const chosen = selection(side), toRekordbox = [], changes = [];
      for (let slot = 0; slot < 3; slot++) {
        const wanted = lever[side] && chosen.includes(slot);
        if (wanted === engine[side][slot]) continue;
        engine[side][slot] = wanted;
        toRekordbox.push([status, 0x70 + slot, 0x7f], [status, 0x70 + slot, 0]);
        changes.push((wanted ? 'liga' : 'desliga') + ' FX' + (slot + 1));
      }
      let log = null;
      if (changes.length || chosen.join('+') !== before) {
        log = 'FX lado ' + (side + 1) + ': selecao=' +
          (chosen.map(function (slot) { return slot + 1; }).join('+') || 'nenhuma') +
          ', alavanca=' + (lever[side] ? 'puxada' : 'solta') +
          (changes.length ? ' -> ' + changes.join(', ') : '');
      }
      return {toRekordbox: toRekordbox, leds: result.output, log: log};
    }

    // LED de botao FX enviado pelo rekordbox: o botao mostra a selecao, nao o efeito ligado.
    function led(status, control) {
      return isButton(status, control) ? state.armedLed(status, control) : null;
    }

    return {input: input, led: led};
  }
  root.createMacFxProfile = createMacFxProfile;
  if (typeof module !== 'undefined' && module.exports) module.exports = {createMacFxProfile};
})(globalThis);
