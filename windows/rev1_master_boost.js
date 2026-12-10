/* Experimental: ganho extra do master, somente rekordbox 7.2.14 Windows x64. */
(function () {
  'use strict';
  const base = Process.getModuleByName('rekordbox.exe').base;
  const vtable = base.add(0x54b5e88), processFn = base.add(0x2de6690);
  // MasterVolume::process le duas constantes: a escala da curva do knob (0..1023, que
  // no original chega a +5 dB) e o ganho fixo de 0 dB usado quando a curva esta desligada,
  // que e o caso observado com a REV1 (o log mostra "curva do knob ativa=0").
  // Cada leitura passa a apontar para uma copia privada ja multiplicada pelo ganho extra.
  const sites = [
    {at: 0x2de66ec, opcode: [0xc5, 0xfa, 0x59, 0x0d], value: 1.7782794 / 32767},
    {at: 0x2de66f6, opcode: [0xc5, 0xfa, 0x10, 0x0d], value: 1},
  ];

  // A pagina das copias e pedida ao Windows, nao ao Frida: memoria do Frida e liberada pelo
  // coletor de lixo ou quando o launcher fecha, e o rekordbox cairia ao ler a constante.
  // Esta continua valida ate o rekordbox encerrar. Precisa ficar a menos de 2 GB do codigo.
  function allocateNearCode() {
    const virtualAlloc = new NativeFunction(Process.getModuleByName('kernel32.dll').getExportByName('VirtualAlloc'),
                                            'pointer', ['pointer', 'size_t', 'uint32', 'uint32']);
    for (let step = 1; step <= 2048; step++) {
      const page = virtualAlloc(base.sub(step * 0x10000), 0x1000, 0x3000, 0x04);  // COMMIT|RESERVE, READWRITE
      if (!page.isNull()) return page;
    }
    throw new Error('sem memoria livre perto do codigo');
  }

  function boost(db) {
    const plan = sites.map(function (site) {
      const code = base.add(site.at);
      for (let i = 0; i < 4; i++) {
        if (code.add(i).readU8() !== site.opcode[i]) throw new Error('codigo inesperado em 0x' + site.at.toString(16));
      }
      const original = code.add(8).add(code.add(4).readS32()).readFloat();
      if (!(Math.abs(original - site.value) <= site.value * 1e-4)) {
        throw new Error('constante inesperada em 0x' + site.at.toString(16));
      }
      return {code: code, original: original};
    });
    const factor = Math.pow(10, db / 20);
    const constants = allocateNearCode();
    plan.forEach(function (item, index) {
      const slot = constants.add(index * 4);
      slot.writeFloat(item.original * factor);
      item.displacement = slot.sub(item.code.add(8)).toInt32();
      if (!item.code.add(8).add(item.displacement).equals(slot)) throw new Error('copia fora do alcance do codigo');
    });
    for (const item of plan) {
      Memory.patchCode(item.code.add(4), 4, function (target) { target.writeS32(item.displacement); });
    }
  }

  const wanted = Number(globalThis.REV1_MASTER_BOOST_DB);
  if (wanted > 0) {
    try {
      boost(wanted);
      send('Master: ganho extra de +' + wanted + ' dB aplicado');
    } catch (e) {
      send('Master: ganho extra NAO aplicado: ' + e.message);
    }
  } else {
    send('Master: ganho extra desligado');
  }

  // Registro da posicao do MASTER LEVEL dentro do motor, para conferencia.
  let master = null, finder = null, seen = null, logged = null;
  function arm() {
    if (finder !== null) return;
    finder = Interceptor.attach(processFn, {
      onEnter(args) {
        if (master !== null) return;
        try {
          if (!args[0].readPointer().equals(vtable)) return;
          master = ptr(args[0].toString());
        } catch (_) { return; }
        setImmediate(function () {
          if (finder !== null) { finder.detach(); finder = null; }
        });
      }
    });
  }
  setInterval(function () {
    if (master === null) return;
    try {
      if (!master.readPointer().equals(vtable)) throw new Error('objeto trocado');
      const text = 'valor=' + Math.round(master.add(0x20).readFloat()) + ' de 1023, curva do knob ativa=' +
                   master.add(0x30).readU8();
      if (text === seen && text !== logged) {
        logged = text;
        send('Master: nivel no motor ' + text);
      }
      seen = text;
    } catch (_) {
      master = null; seen = null;
      arm();
    }
  }, 500);
  arm();
})();
