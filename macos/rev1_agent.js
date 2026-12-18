/* Agente REV1 para o rekordbox 6.8.5.0002 Intel do Mac. Roda dentro do rekordbox,
   carregado pelo Frida Gadget que o instalador embute na copia do aplicativo.
   Os enderecos valem somente para o executavel conferido pelo instalador (SHA-256).
   Experimental: escrito a partir da analise do executavel, sem teste no Mac. */
(function () {
  'use strict';
  const config = globalThis.REV1_CONFIG || {};
  const keep = [];  // memoria que precisa continuar alocada enquanto o rekordbox roda
  // Funcao exportada por qualquer biblioteca carregada (o nome da chamada mudou no Frida 17).
  function exported(name) {
    return typeof Module.getGlobalExportByName === 'function'
      ? Module.getGlobalExportByName(name) : Module.getExportByName(null, name);
  }

  // ---- registro em arquivo: ~/Library/Logs/rekordbox-rev1.log
  const logger = (function () {
    let file = null, lines = 0, failed = false;
    function open() {
      try {
        const libc = function (name, result, args) {
          return new NativeFunction(exported(name), result, args);
        };
        const home = libc('getenv', 'pointer', ['pointer'])(Memory.allocUtf8String('HOME'));
        const folder = home.isNull() ? '/tmp' : home.readUtf8String() + '/Library/Logs';
        const path = folder + '/rekordbox-rev1.log';
        try {
          libc('rename', 'int', ['pointer', 'pointer'])(
            Memory.allocUtf8String(path), Memory.allocUtf8String(folder + '/rekordbox-rev1.anterior.log'));
        } catch (_) {}
        file = new File(path, 'w');
      } catch (error) {
        failed = true;
        console.log('REV1: sem arquivo de registro: ' + error);
      }
    }
    return function (text) {
      const now = new Date();
      const stamp = [now.getHours(), now.getMinutes(), now.getSeconds()].map(function (n) {
        return ('0' + n).slice(-2);
      }).join(':') + '.' + ('00' + now.getMilliseconds()).slice(-3);
      if (file === null && !failed) open();
      if (file === null) { console.log('REV1 ' + stamp + ' ' + text); return; }
      if (lines > 6000) return;  // um registro sem fim nao ajuda ninguem
      lines++;
      try {
        file.write(stamp + ' ' + (lines > 6000 ? 'registro cheio; nada mais sera anotado' : text) + '\n');
        file.flush();
      } catch (_) {}
    };
  })();
  function guard(what, fn) {
    try { return fn(); } catch (error) { logger(what + ': ERRO ' + error); return undefined; }
  }

  logger('agente REV1 iniciado' + (config.version ? ' (' + config.version + ')' : ''));
  const main = guard('modulo', function () {
    const first = Process.enumerateModules()[0];
    if (!first || first.name !== 'rekordbox') throw new Error('modulo principal inesperado: ' + (first && first.name));
    return first;
  });
  if (!main) return;
  const base = main.base;

  // ---- o executavel precisa ser exatamente o analisado: confere o inicio de cada funcao usada
  const KNOWN = {
    0x150e8e0: '554889e541574156534883ec384989f6',  // DeviceMidi::midiInDataForThread
    0x150dd60: '554889e54157415641554154534883ec',  // DeviceMidi::handleIncomingMidiMessage
    0x1bdecc0: '554889e54157415641554154534881ec',  // juce::MidiOutput::sendMessageNow
    0xff09d0: '554889e54157415641554154534881ec',   // MidiMapDDJFLX4::MidiMapDDJFLX4
    0xff8820: '554889e553504889fb488d05181e0e03',   // MidiMapDDJFLX4::~MidiMapDDJFLX4
    0x1a58600: '554889e54157415641554154534883ec',  // HeadPhoneVolume::HeadPhoneVolume
    0x1a58b90: '554889e54157415653504989ff488d05',  // HeadPhoneVolume::~HeadPhoneVolume
  };
  function bytesHex(pointer, count) {
    const data = new Uint8Array(pointer.readByteArray(count));
    let text = '';
    for (let i = 0; i < data.length; i++) text += ('0' + data[i].toString(16)).slice(-2);
    return text;
  }
  const compatible = guard('conferencia do executavel', function () {
    for (const offset of Object.keys(KNOWN)) {
      const found = bytesHex(base.add(Number(offset)), 16);
      if (found !== KNOWN[offset]) {
        throw new Error('funcao em 0x' + Number(offset).toString(16) + ' diferente do build 6.8.5.0002 (' + found + ')');
      }
    }
    return true;
  });
  if (!compatible) { logger('nada foi alterado neste rekordbox'); return; }

  // ---- processos: copias do rekordbox criadas por fork() nao podem ficar presas
  // O rekordbox cria copias de si mesmo com fork() (banco de dados interno, licenca) que
  // terminam chamando exit(). O Frida Gadget intercepta exit/abort e nao acompanha o fork:
  // na copia a thread dele nao existe e o exit() esperaria por ela para sempre. Cada copia
  // presa ocupa um processo, ate o Mac recusar novos ("fork: Resource temporarily
  // unavailable", relatado em 18/12/2026). Por isso exit e abort chamados pelo rekordbox
  // passam por um trecho que, quando esta numa copia, encerra direto pelo sistema.
  const getpid = guard('processos', function () { return new NativeFunction(exported('getpid'), 'int', []); });
  const ownPid = getpid ? getpid() : -1;
  const exitsProtected = guard('processos', function () {
    if (!getpid) throw new Error('getpid indisponivel');
    const IMPORTS = [
      {name: 'exit', stub: 0x2209fc8, code: 'ff25f28adc01', slot: 0x3fd2ac0, status: null},
      {name: 'abort', stub: 0x2209d94, code: 'ff25368adc01', slot: 0x3fd27d0, status: 134},
    ];
    for (const item of IMPORTS) {
      if (bytesHex(base.add(item.stub), 6) !== item.code) throw new Error('importacao de ' + item.name + ' diferente do esperado');
    }
    const page = Memory.alloc(Process.pageSize);
    const entries = IMPORTS.map(function (item, index) {
      const start = page.add(index * 64);
      let cursor = start;
      const put = function (bytes) { for (const byte of bytes) { cursor.writeU8(byte); cursor = cursor.add(1); } };
      const address = function (pointer) { cursor.writePointer(pointer); cursor = cursor.add(8); };
      const number = function (value) { cursor.writeS32(value); cursor = cursor.add(4); };
      put([0x57, 0x48, 0xb8]); address(exported('getpid'));  // push rdi; mov rax, getpid
      put([0xff, 0xd0, 0x5f, 0x3d]); number(ownPid);         // call rax; pop rdi; cmp eax, pid principal
      put([0x75, 0x0c, 0x48, 0xb8]); address(exported(item.name));  // jne copia; mov rax, funcao original
      put([0xff, 0xe0]);                                     // jmp rax (processo principal: tudo como antes)
      if (item.status !== null) { put([0xbf]); number(item.status); }  // copia: mov edi, codigo
      put([0xb8, 0x01, 0x00, 0x00, 0x02, 0x0f, 0x05, 0x0f, 0x0b]);  // mov eax, SYS_exit; syscall; ud2
      return {item: item, start: start};
    });
    if (Memory.protect(page, Process.pageSize, 'r-x') === false) throw new Error('memoria do trecho de saida recusada');
    keep.push(page);
    for (const entry of entries) base.add(entry.item.slot).writePointer(entry.start);
    logger('processos: exit e abort protegidos nas copias criadas por fork (pid principal ' + ownPid + ')');
    return true;
  });
  if (!exitsProtected) logger('processos: ATENCAO - protecao de saida nao instalada; a vigilancia abaixo e a unica defesa');

  // Vigilancia: conta os processos que usam este mesmo executavel. Em uso normal ha no
  // maximo um ou dois alem do principal; se passarem do limite, sao encerrados e anotados.
  guard('processos', function () {
    if (!getpid) return;
    const listAll = new NativeFunction(exported('proc_listallpids'), 'int', ['pointer', 'int']);
    const pidPath = new NativeFunction(exported('proc_pidpath'), 'int', ['int', 'pointer', 'uint32']);
    const kill = new NativeFunction(exported('kill'), 'int', ['int', 'int']);
    const CAPACITY = 8192, LIMIT = 8;
    const pids = Memory.alloc(CAPACITY * 4), text = Memory.alloc(4096);
    keep.push(pids, text);
    function pathOf(pid) { return pidPath(pid, text, 4096) > 0 ? text.readUtf8String() : null; }
    const ownPath = pathOf(ownPid);
    if (!ownPath) throw new Error('caminho do executavel indisponivel');
    let last = -1, stopped = 0;
    function scan() {
      if (getpid() !== ownPid) return;  // numa copia criada por fork nada disto vale
      const total = Math.min(listAll(pids, CAPACITY * 4), CAPACITY);
      const copies = [];
      for (let i = 0; i < total; i++) {
        const pid = pids.add(i * 4).readS32();
        if (pid > 0 && pid !== ownPid && pathOf(pid) === ownPath) copies.push(pid);
      }
      if (copies.length !== last) {
        last = copies.length;
        logger('processos: ' + total + ' no Mac; copias deste rekordbox alem da principal: ' + copies.length +
               (copies.length ? ' (pids ' + copies.slice(0, 12).join(', ') + ')' : ''));
      }
      if (copies.length > LIMIT) {
        for (const pid of copies) kill(pid, 9);
        stopped += copies.length;
        last = -1;
        logger('processos: PROTECAO - ' + copies.length + ' copias acumuladas foram encerradas (total ' + stopped + ')');
      }
    }
    scan();
    setInterval(function () { guard('processos', scan); }, 5000);
  });

  const FLX4_MAP = base.add(0x40da648);        // vptr de djplay::MidiMapDDJFLX4
  const SCRATCH = base.add(0x40ebb78);         // vptr de DjController::ScratchProcessor
  function fn(offset, result, args) { return new NativeFunction(base.add(offset), result, args); }
  function virtual(object, slot, result, args) {
    return new NativeFunction(object.readPointer().add(slot).readPointer(), result, args);
  }

  // ---- ganho extra do master (o mesmo recurso do Windows)
  // MasterVolume::processBlock multiplica pela curva do knob (0x1a55c4c) ou usa 1.0 (0x1a55c56);
  // as duas instrucoes passam a ler copias multiplicadas pelo ganho.
  guard('master', function () {
    const db = Math.min(Math.max(Number(config.masterBoostDb) || 0, 0), 12);
    if (!(db > 0)) { logger('master: sem ganho extra'); return; }
    const gain = Math.pow(10, db / 20);
    const sites = [{at: 0x1a55c4c, opcode: 'f30f5905', constant: 0x2649e58},
                   {at: 0x1a55c56, opcode: 'f30f1005', constant: 0x220db64}];
    for (const site of sites) {
      const code = base.add(site.at);
      if (bytesHex(code, 4) !== site.opcode ||
          !code.add(8).add(code.add(4).readS32()).equals(base.add(site.constant))) {
        throw new Error('instrucao de ganho em 0x' + site.at.toString(16) + ' diferente do esperado');
      }
    }
    const store = Memory.alloc(Process.pageSize, {near: base.add(sites[0].at), maxDistance: 0x70000000});
    keep.push(store);
    sites.forEach(function (site, index) {
      const code = base.add(site.at), slot = store.add(index * 8);
      slot.writeFloat(base.add(site.constant).readFloat() * gain);
      const displacement = slot.sub(code.add(8)).toInt32();
      if (!code.add(8).add(displacement).equals(slot)) throw new Error('memoria do ganho fora de alcance');
      Memory.patchCode(code.add(4), 4, function (target) { target.writeS32(displacement); });
    });
    logger('master: +' + db + ' dB aplicado');
  });

  // ---- fone: MASTER CUE audivel
  // HeadPhoneVolume: +0x48 posicao CUE<->MASTER (0..255), +0x50 ponteiro para os bits de CUE
  // dos canais, +0x68 MASTER CUE. A REV1 nao tem o knob de mistura, entao a posicao fica em
  // CUE (0) e o master some do fone; aqui ela acompanha os botoes, como no Windows.
  const core = guard('logica de FX', function () {
    return globalThis.createRev1MacCore(globalThis.createRev1FxCueState,
                                        {sync: config.sync !== false, beats: config.beats !== false});
  });
  if (!core) { logger('fone, FX e SYNC nao foram ligados'); return; }
  guard('fone', function () {
    const phones = [];
    let last = null;
    Interceptor.attach(base.add(0x1a58600), {
      onEnter: function (args) { this.object = args[0]; },
      onLeave: function () {
        const object = this.object;
        if (!phones.some(function (item) { return item.equals(object); })) phones.push(object);
        logger('fone: mixer de fone identificado');
      }
    });
    Interceptor.attach(base.add(0x1a58b90), {
      onEnter: function (args) {
        for (let i = phones.length - 1; i >= 0; i--) if (phones[i].equals(args[0])) phones.splice(i, 1);
      }
    });
    setInterval(function () {
      for (const object of phones.slice()) {
        try {
          const mask = object.add(0x50).readPointer();
          if (mask.isNull()) continue;
          const master = object.add(0x68).readU8() !== 0, cues = mask.readU32() & 0x0f;
          const wanted = core.mix(master, cues), position = object.add(0x48);
          if (position.readFloat() !== wanted) position.writeFloat(wanted);
          const text = 'fone: MASTER CUE=' + (master ? 'ligado' : 'desligado') + ' CUE dos canais=' +
            cues.toString(2) + ' posicao=' + wanted;
          if (text !== last) { last = text; logger(text); }
        } catch (error) {
          if (last !== 'erro') { last = 'erro'; logger('fone: ERRO ' + error); }
        }
      }
    }, 120);
    logger('fone: pronto');
  });

  // ---- jogs dos decks 3 e 4
  // O construtor do mapa FLX4 cria os processadores de jog so para os decks 1 e 2, mas a
  // tabela (mapa+0x80200 scratch, mapa+0x80220 busca) tem 4 posicoes e o carregamento do
  // CSV liga cada controle de jog ao processador do deck dele. Criando os dos decks 3 e 4
  // logo depois do construtor, com os mesmos parametros, o proprio rekordbox faz o resto.
  guard('jogs', function () {
    const operatorNew = new NativeFunction(exported('_Znwm'), 'pointer', ['ulong']);
    const stringNew = fn(0x1c27ff0, 'void', ['pointer', 'pointer']);
    const stringDelete = fn(0x1c25470, 'void', ['pointer']);
    const timeStamp = fn(0x11b22a0, 'pointer', ['int', 'double', 'double', 'int']);
    const scan = fn(0x11b2480, 'pointer', ['int', 'int', 'int', 'int']);
    const jogNew = fn(0x13386f0, 'void', ['pointer', 'int', 'pointer', 'pointer']);
    const SCRATCH_TABLE = 0x80200, SEARCH_TABLE = 0x80220;

    function create(map, table, deck, name, processor) {
      const object = operatorNew(0xc0), text = Memory.alloc(16);
      stringNew(text, Memory.allocUtf8String(name));
      jogNew(object, deck, text, processor);
      stringDelete(text);
      map.add(table + (deck - 1) * 8).writePointer(object);
      // mesma chamada do construtor: contagem por volta lida do mapa (720 na FLX4)
      virtual(processor, 0x8, 'void', ['pointer', 'int'])(processor, map.add(0x80a78).readS32());
      return object;
    }
    // Modo vinil igual ao do deck 1 (o construtor le a preferencia; aqui ela e copiada).
    function copyVinyl(map, processor) {
      const first = map.add(SCRATCH_TABLE).readPointer();
      if (first.isNull()) return 'deck 1 sem processador';
      const chain = first.add(0xb8).readPointer();
      if (chain.isNull() || chain.add(0x20).readS32() !== 3) return 'cadeia do deck 1 inesperada';
      const scratch = chain.add(0x38).readPointer();
      if (scratch.isNull() || !scratch.readPointer().equals(SCRATCH)) return 'scratch do deck 1 inesperado';
      const vinyl = scratch.add(0xf8).readU8() !== 0;
      virtual(processor, 0x18, 'void', ['pointer', 'int'])(processor, vinyl ? 1 : 0);
      return 'vinil=' + (vinyl ? 'ligado' : 'desligado');
    }
    function addDecks(map) {
      if (map.isNull() || !map.readPointer().equals(FLX4_MAP)) { logger('jogs: mapa inesperado; nada criado'); return; }
      for (const deck of [3, 4]) {
        const slot = (deck - 1) * 8;
        if (!map.add(SCRATCH_TABLE + slot).readPointer().isNull() ||
            !map.add(SEARCH_TABLE + slot).readPointer().isNull()) {
          logger('jogs: deck ' + deck + ' ja tem processador; nada criado');
          continue;
        }
        const processor = timeStamp(deck, 1.0, 2.1, 3);
        create(map, SCRATCH_TABLE, deck, '@JogScratch', processor);
        create(map, SEARCH_TABLE, deck, '@JogSearch', scan(deck, 1, 10, 0));
        logger('jogs: processadores do deck ' + deck + ' criados (' + copyVinyl(map, processor) + ')');
      }
    }
    Interceptor.attach(base.add(0xff09d0), {
      onEnter: function (args) { this.map = args[0]; },
      onLeave: function () {
        const map = this.map;
        guard('jogs', function () { addDecks(map); });
      }
    });
    // O destrutor do mapa so apaga os dos decks 1 e 2; os criados aqui sao apagados antes.
    Interceptor.attach(base.add(0xff8820), {
      onEnter: function (args) {
        const map = args[0];
        guard('jogs', function () {
          for (const table of [SCRATCH_TABLE, SEARCH_TABLE]) {
            for (const deck of [3, 4]) {
              const slot = map.add(table + (deck - 1) * 8), object = slot.readPointer();
              if (object.isNull()) continue;
              slot.writePointer(NULL);
              virtual(object, 0x8, 'void', ['pointer'])(object);
            }
          }
          logger('jogs: processadores dos decks 3 e 4 liberados');
        });
      }
    });
    logger('jogs: pronto (decks 3 e 4 serao criados quando a REV1 conectar)');
  });

  // ---- MIDI: FX no estilo Serato, SYNC e BEAT
  guard('midi', function () {
    const incoming = fn(0x150dd60, 'void', ['pointer', 'pointer', 'pointer']);
    const sendNow = fn(0x1bdecc0, 'void', ['pointer', 'pointer']);
    const OWN = -7.25;  // carimbo de tempo das mensagens que o proprio agente envia a REV1
    let device = null, inputs = 0, others = 0, lastStamp = 0;

    function midiBytes(message) {
      if (message.add(0x10).readS32() !== 3) return null;
      const allocated = message.add(8).readPointer();
      return allocated.isNull() ? message.add(0x14) : allocated;
    }
    function write(bytes, message) {
      bytes.writeU8(message[0]);
      bytes.add(1).writeU8(message[1]);
      bytes.add(2).writeU8(message[2]);
    }
    function build(message, stamp) {
      const object = Memory.alloc(0x20);
      object.writeDouble(stamp);
      object.add(8).writePointer(NULL);
      object.add(0x10).writeS32(3);
      write(object.add(0x14), message);
      return object;
    }
    function hex(message) {
      return message.map(function (byte) { return ('0' + byte.toString(16)).slice(-2); }).join(' ');
    }
    // Entrega ao rekordbox pela fila de entrada do proprio dispositivo: a mesma funcao que
    // o macOS chama quando chega MIDI; ela so enfileira e pode ser chamada de qualquer thread.
    function deliver(target, messages) {
      for (const message of messages) incoming(target, NULL, build(message, lastStamp));
    }
    function leds(target, messages) {
      if (!messages.length) return;
      const helper = target.add(0x3f0).readPointer();
      const output = helper.isNull() ? NULL : helper.add(0x160).readPointer();
      if (output.isNull()) { logger('FX: saida MIDI da REV1 indisponivel; LED nao enviado'); return; }
      for (const message of messages) sendNow(output, build(message, OWN));
    }
    function apply(target, result) {
      if (result.log) logger(result.log);
      deliver(target, result.inject);
      leds(target, result.leds);
    }

    // Toda mensagem da REV1 passa por midiInDataForThread, na thread de entrada do
    // dispositivo, antes de o mapa FLX4 ser consultado. E o unico ponto que serve: o mapa
    // trata os botoes FX (94/95 70-72) ali mesmo, como liga/desliga ao apertar, e nao os
    // repassa adiante. A mensagem e trocada no lugar e segue trocada para o restante do
    // rekordbox (a copia e local da thread e e sobrescrita pela mensagem seguinte).
    Interceptor.attach(base.add(0x150e8e0), {
      onEnter: function (args) {
        let bytes = null, original = null, replaced = false;
        try {
          const target = args[0], map = target.add(0x298).readPointer();
          if (map.isNull() || !map.readPointer().equals(FLX4_MAP)) return;
          bytes = midiBytes(args[1]);
          if (bytes === null) return;
          const status = bytes.readU8();
          if ((status & 0xf0) !== 0x90) return;  // jogs, faders e knobs passam direto
          original = [status, bytes.add(1).readU8(), bytes.add(2).readU8()];
          lastStamp = args[1].readDouble();
          if (device === null || !device.equals(target)) {
            device = target;
            logger('midi: REV1 identificada; mensagens chegando ao agente');
            deliver(target, core.reset());
          }
          const result = core.input(original[0], original[1], original[2], Date.now());
          if (result === null) {
            // Canais de FX: anota o que passou sem tratamento (inclui o que o proprio agente
            // enfileirou, notas 74-76 e 7a-7d), para conferir o caminho pelo registro.
            if ((original[0] === 0x94 || original[0] === 0x95) && others < 150) {
              others++;
              logger('midi: rekordbox recebe ' + hex(original) +
                     (original[1] >= 0x74 && original[1] <= 0x7d ? ' (enviado pelo agente)' : ' (da REV1, sem alteracao)'));
            }
            return;
          }
          if (inputs < 400) {
            inputs++;
            logger('midi: REV1 enviou ' + hex(original) +
                   (result.replace ? ' -> rekordbox recebe ' + hex(result.replace) : '') +
                   (result.inject.length ? ' + ' + result.inject.map(hex).join(', ') : ''));
          }
          if (result.replace) {
            write(bytes, result.replace);
            replaced = true;
          }
          apply(target, result);
          if (result.schedule) {
            const schedule = result.schedule;
            setTimeout(function () {
              guard('FX', function () { apply(target, core.flush(schedule.side, schedule.generation)); });
            }, 80);
          }
        } catch (error) {
          // Em caso de erro a mensagem volta a ser a original: o botao age como no FLX4.
          if (replaced) { try { write(bytes, original); } catch (_) {} }
          logger('midi: ERRO na entrada: ' + error);
        }
      }
    });

    Interceptor.attach(base.add(0x1bdecc0), {
      onEnter: function (args) {
        this.restore = null;
        try {
          const bytes = midiBytes(args[1]);
          if (bytes === null) return;
          const status = bytes.readU8();
          if ((status & 0xf0) !== 0x90 || args[1].readDouble() === OWN) return;
          const control = bytes.add(1).readU8(), value = bytes.add(2).readU8();
          const result = core.output(status, control, value, Date.now());
          if (result.log) logger(result.log);
          if (result.value === null) return;
          this.restore = {address: bytes.add(2), value: value};
          this.restore.address.writeU8(result.value);
        } catch (error) { logger('midi: ERRO na saida: ' + error); }
      },
      onLeave: function () {
        if (this.restore === null) return;
        try { this.restore.address.writeU8(this.restore.value); }
        catch (error) { logger('midi: ERRO restaurando o LED: ' + error); }
      }
    });
    logger('midi: pronto (FX no estilo Serato' + (config.sync !== false ? ', SYNC' : '') +
           (config.beats !== false ? ', BEAT em grupo' : '') + ')');
  });
})();
