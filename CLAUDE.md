# Orientações para trabalhar neste projeto

Responda ao proprietário em português do Brasil. Este repositório é um projeto experimental para usar a controladora Pioneer DJ DDJ-REV1 com instalações próprias do rekordbox. Leia `README.md` e inspecione o estado atual dos arquivos antes de modificar qualquer coisa. O proprietário informou que o projeto no macOS parou de funcionar; descubra o sintoma e a versão realmente em uso antes de supor a causa.

## Pastas e alvos

- `macos/`: instalador, mapeamento, diagnósticos e experimentos para rekordbox **6.8.5.0002 x86-64**. Ambiente informado: MacBook Pro 2011 Intel, 8 GB, Ventura 13.7.8. O aplicativo original é esperado em `/Applications/rekordbox 6/rekordbox.app`.
- `windows/`: instalador, launcher, estado de FX/CUE e experimento de jogs para rekordbox **7.2.14 x64**. É referência para o comportamento desejado, não para endereços, estruturas ou APIs no Mac.
- O arquivo original `rekordbox` não é distribuído no repositório. Os instaladores validam builds e hashes específicos; preserve essas verificações.
- Em um checkout dentro de `rev1-to-flx4`, `../tradutor-rev1-flx4/`, `../macos-rev1-6.8.5/` e `../ESTUDO_rev1_to_flx4.md` são materiais locais adjacentes e podem não existir em outro computador nem estar incluídos no GitHub. Não presuma acesso a eles.

## Comportamento desejado e resultados informados

- A REV1 no Windows é a referência funcional. No Mac, o usuário quer os botões FX 1–3 para selecionar efeitos e as alavancas para ativá-los, como na REV1 com Serato.
- Diagnóstico real no Mac: eventos de giro e toque foram recebidos para os quatro decks; os processadores estavam presentes nos decks 1 e 2 e ausentes nos decks 3 e 4. Isso não prova como criá-los no macOS.
- No modo Sampler, pads 1–3 devem controlar DRUMS, VOCAL e INST. O usuário relatou LEDs invertidos. As funcionalidades de stems e o estado dos LEDs exigem confirmação na controladora.
- O usuário confirmou que o controle Level/Depth se move e altera a intensidade audível do FX 2 dos dois lados. Preserve esse comportamento; o problema é a seleção/ativação diferente do Serato.
- Master baixo e fone/CUE foram relatados como possíveis problemas, sem causa ou solução confirmadas.
- Eventos MIDI observados na porta `DDJ-REV1`: FX 1–3 `94 70` a `94 72` e `95 70` a `95 72`; alavancas `94 50` e `95 50`. Level/Depth apresentou `B4 02/22` e `B5 02/22`. Pads stems `97`/`99` com controles `30`–`32` foram observados. Não infira execução completa ou endereços de motor a partir desses registros.
- Um perfil que copiava o mapeamento pessoal Windows para o Mac foi revertido no commit `d605acc` após regressões. Uma correção de LED foi preparada em outro ambiente como trabalho local não publicado e pode não existir neste checkout. Examine o estado real dos arquivos.

## Estado em 10/12/2026

- **Windows (testado pelo proprietário na REV1 nesse dia):** o launcher `windows/iniciar.cmd` ativa os jogs 3/4 sozinho, AUTO LOOP usa `AutoLoop`, o botão SAMPLER abre o modo STEMS (`Stems`), os pads 1–4 do Sampler são DRUMS/VOCAL/INST/BASS, o fone funciona com MASTER CUE e CUE dos quatro decks e o master recebe +12 dB (`windows/rev1_master_boost.js`). SYNC no estilo Serato está implementado; no log as decisões saíram como planejado, sem relato do proprietário.
- **macOS (nada disso testado no Mac):** o objetivo é paridade com o Windows. `macos/install.py --completo` cria a cópia `rekordbox REV1 Completo 6.8.5.app` com as trocas de mapeamento que o executável 6.8.5 declarar (AUTO LOOP, modo STEMS, pads de stems); `bash macos/testar-no-mac.command` faz diagnóstico, verificação e instalação com confirmação e grava `relatorio-mac.txt`. A tabela "paridade com o Windows" do README lista o que falta.
- **FX no Mac (14/12/2026, não testado no Mac):** `bash macos/fx-no-mac.command` prepara o Frida e a cópia de diagnóstico e roda `macos/fx_serato.py`, que carrega `windows/rev1_fx_cue_state.js` + `macos/fx_profile.js` + `macos/fx_serato_hook.js`. O adaptador troca no lugar a mensagem MIDI de entrada (`0x150dd60`), reentrega as extras na mesma thread e envia um toque (aperta e solta) em `FXn-mOn` para alternar cada efeito; o estado é acompanhado em malha aberta. O LED da seleção vai pela API CoreMIDI e pela troca do valor na saída (`0x1bdecc0`). O executável 7.2.14 também tem funções `FXn-mOnMomentary` (usadas pela REV5); o diagnóstico informa se o 6.8.5 as tem, o que permitiria trocar a malha aberta por ligar/desligar direto.
- **Erro no Mac relatado em 14/12/2026:** o rekordbox não abriu, com "Communication with rekordboxAgent failed" (FAQ Q600139). Causa não confirmada; a hipótese principal é um `rekordboxAgent` deixado aberto por outra cópia. Os scripts `.command` oferecem encerrá-lo antes de abrir e o diagnóstico lista agentes, assinaturas e processos. Peça o `relatorio-mac.txt` e qual cópia falhou.
- **Pendente no Mac:** SYNC estilo Serato, fone, ganho do master e jogs 3/4. No Windows essas funções usam endereços do executável 7.2.14 (ver `windows/*.js`), que não valem para o Mac; é preciso localizar os equivalentes no executável Intel 6.8.5 (classes `MasterVolume`, `HeadPhoneVolume`, processadores de jog) e rodá-los pelo Frida na cópia de diagnóstico. O desenvolvimento principal é feito numa máquina Windows sem acesso a esse executável.
- O sintoma original de "o macOS parou de funcionar" nunca foi descrito; registre a mensagem e a saída de `python3 diagnostico.py` antes de qualquer correção.

## Fluxo de trabalho

- Antes de alterações destrutivas, instalação, substituição de aplicativos ou mapeamentos, identifique a instalação e preserve backups. O mapeamento pessoal pode ser compartilhado entre cópias do rekordbox. Diferencie observações de hipóteses; não informe que um recurso funciona no hardware sem teste físico.
- Se o problema atual for que o aplicativo não abre ou parou de funcionar, obtenha a mensagem e diagnostique versão, assinatura e configuração antes de implementar novas intervenções. Siga as instruções atuais do README para diagnóstico e restauração.
- Quando precisar observar a REV1, informe exatamente qual cópia abrir, os comandos e as ações de teste. Não assuma que o Frida consegue anexar: neste Mac funcionou na cópia de diagnóstico com `--debug` e sudo; a senha não deve ser compartilhada.
- Testes existentes: em `macos`, `python3 -m unittest -v test_install.py test_diagnostico_jogs.py test_preparar_diagnostico.py test_fx_serato.py` e, se Node estiver disponível, `node test_fx_profile.js`, `node test_fx_serato_hook.js` e `node test_stems_led.js`. Testes isolados não substituem testes no macOS com a controladora.
- Não faça commit, push ou alterações no GitHub sem pedido explícito do usuário. Não inclua executáveis proprietários, bibliotecas, credenciais, dados pessoais ou backups no repositório.
- O texto deste arquivo dá contexto ao Claude Code; não concede acesso automático a máquinas ou pastas externas. O usuário deve abrir o projeto correto e conceder permissões no ambiente onde o Claude está rodando.
