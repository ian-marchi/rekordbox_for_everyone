# DDJ-REV1 no rekordbox: macOS e Windows

Projeto experimental que adapta uma instalação própria do rekordbox para reconhecer a controladora Pioneer DJ **DDJ-REV1** usando um perfil baseado na DDJ-FLX4. O repositório contém instaladores, mapeamentos e código-fonte; **não inclui nem distribui o rekordbox**. Não é um projeto oficial da AlphaTheta/Pioneer DJ.

## Compatibilidade e estado dos testes

| Plataforma | Versão exata | Situação |
|---|---|---|
| macOS Intel | rekordbox **6.8.5.0002** | Alvo: MacBook Pro 2011 com Ventura 13.7.8. Alterações verificadas no executável original; **a cópia e a controladora ainda precisam ser testadas no Mac**. |
| Windows x64 | rekordbox **7.2.14**, build identificado pelo SHA-256 abaixo | Reconhecimento e jogs 1–4 testados com uma REV1. A ativação dos jogs 3/4 foi confirmada em memória; o procedimento de instalação e inicialização publicado requer teste de ponta a ponta em uma instalação limpa. |

O instalador recusa executáveis com hash diferente, mesmo que a versão exibida seja a mesma. O **mesmo CSV de mapeamento dos quatro decks** usado no Windows já está incluído no Mac. **A correção dos processadores de jog 3/4 e o mixer de fone do Windows ainda não foram portados para o Mac; os FX no estilo Serato foram portados, mas ainda não testados nele.** As entradas do CSV, por si só, não comprovam que os jogs 3/4 funcionem nele.

## macOS — prioridade para o MacBook Pro 2011

### Requisitos

1. Mac Intel com macOS Ventura 13.7.8 e rekordbox **6.8.5.0002** instalado em `/Applications/rekordbox 6/rekordbox.app`. Instale o software original por uma fonte oficial da AlphaTheta/Pioneer DJ.
2. Python 3 disponível no Terminal (`python3 --version`).
3. A pasta completa deste repositório. Em GitHub, escolha **Code → Download ZIP**, descompacte o arquivo e abra o Terminal na pasta `macos` dentro dele. Por exemplo, se foi extraído em Downloads:

   ```bash
   cd ~/Downloads/rekordbox_for_everyone-main/macos
   ```

### Teste rápido (um passo)

Baixe a pasta do projeto (GitHub → **Code → Download ZIP**, ou `git pull` numa pasta já clonada), feche o rekordbox e, no Terminal, dentro da pasta `macos`, execute:

```bash
bash testar-no-mac.command
```

O script roda o diagnóstico somente de leitura, verifica o perfil completo, pergunta antes de instalar a cópia **`rekordbox REV1 Completo 6.8.5`** e antes de abri-la, e grava tudo em `relatorio-mac.txt` na mesma pasta. Esse relatório mostra caminhos da sua pasta de usuário; envie o texto a quem estiver ajudando, mas ele não entra no Git. As seções seguintes descrevem cada etapa separadamente.

### Se aparecer "Communication with rekordboxAgent failed"

Em 14/12/2026 o proprietário relatou que o rekordbox do Mac não abriu e mostrou essa mensagem (FAQ Q600139 da Pioneer). A causa neste Mac **ainda não foi confirmada**. O que se sabe e o que é hipótese:

* O `rekordboxAgent` é um programa auxiliar que vem dentro de cada `rekordbox.app` e continua aberto depois que o rekordbox fecha. **Hipótese principal:** um agente deixado aberto por outra cópia (o rekordbox original ou outra cópia REV1) impede a cópia aberta depois de falar com o agente dela. Por isso `testar-no-mac.command` e `fx-no-mac.command` agora mostram qualquer `rekordboxAgent` que tenha sobrado e perguntam se devem encerrá-lo antes de abrir a cópia.
* A FAQ da Pioneer atribui o erro a antivírus, firewall ou VPN que bloqueiam a comunicação local entre o rekordbox e o agente; se houver algum desses no Mac, desative-o temporariamente para testar.
* Outra hipótese é a assinatura local do agente dentro da cópia. O diagnóstico passa a mostrar, para cada cópia, onde está o agente embutido, se a assinatura dele é válida e quais processos do rekordbox estão abertos.

Rode de novo `bash testar-no-mac.command`, aceite encerrar o agente que sobrou e envie o `relatorio-mac.txt`, dizendo **qual cópia** mostrou o erro e se o rekordbox original também mostra.

### FX no estilo Serato (botões selecionam, a alavanca aplica)

Como na REV1 com o Serato:

* tocar em FX 1, 2 ou 3 só **seleciona** o efeito e acende o LED do botão; nada é aplicado ao som;
* a **alavanca** liga os efeitos selecionados enquanto estiver puxada (ou travada em LOCK) e os desliga ao voltar;
* apertar dois ou três botões **ao mesmo tempo** seleciona exatamente esses;
* com um efeito selecionado, tocar em outro troca a seleção; tocar de novo no único selecionado deixa todos desligados.

Isso não cabe no mapeamento: é feito por um adaptador que fica ligado ao rekordbox pelo Frida enquanto um Terminal estiver aberto. Na pasta `macos`:

```bash
bash fx-no-mac.command
```

O script pergunta antes de cada etapa: baixar o Frida 16.5.9 para a pasta `.venv`, criar a cópia **`rekordbox REV1 Diagnostico 6.8.5`** (a única em que o Frida conseguiu conectar neste Mac; ela é feita a partir da cópia REV1 já instalada), abrir essa cópia e, por fim, ligar o adaptador com `sudo`. A senha do Mac é digitada somente no Terminal. Deixe os efeitos **desligados na tela** antes do primeiro uso e mantenha o Terminal aberto; `Ctrl+C` encerra e os botões voltam a ligar o efeito direto. Acrescente `--led-stems` para aplicar junto a inversão experimental dos LEDs dos pads de stems.

**Ainda não testado no Mac.** A lógica foi testada só com um rekordbox simulado. Pontos a observar e relatar, com as linhas `FX ...` que aparecem no Terminal:

* O rekordbox liga e desliga cada efeito com o mesmo comando ("alternar"), e o adaptador acompanha o estado por conta própria. Se um efeito já estiver ligado na tela quando o adaptador começar, ou for ligado com o mouse, a alavanca fica invertida para ele; clique no ON desse efeito na tela uma vez para acertar.
* O LED da seleção é enviado direto à REV1 pelo CoreMIDI do macOS. Se o Terminal mostrar `FX: LED de selecao nao enviado`, os efeitos funcionam, mas o LED só acende quando o rekordbox envia algo.
* FX 1, 2 e 3 são os três efeitos de cada unidade de FX do rekordbox; a unidade precisa estar no modo com três efeitos para os botões 2 e 3 terem o que ligar.
* Diferente do Windows, SHIFT + FX 2/3 continua ajustando o beat só do primeiro efeito.

### Instalar e testar

Feche o rekordbox antes de começar. No Terminal, execute:

```bash
python3 install.py --check
python3 install.py
```

O primeiro comando apenas verifica a compatibilidade; execute o segundo somente se a verificação passar. Se o aplicativo original estiver em outro caminho, informe-o em ambos os comandos, por exemplo:

```bash
python3 install.py --app "/Applications/Outro local/rekordbox.app" --check
python3 install.py --app "/Applications/Outro local/rekordbox.app"
```

O instalador cria **`~/Applications/rekordbox REV1 6.8.5.app`**, preservando o aplicativo original, e não substitui uma cópia já existente. Se houver um mapeamento pessoal REV1 em um dos caminhos conhecidos, salva um backup antes de substituí-lo. Ele assina a cópia localmente; a verificação da assinatura não garante que o programa abrirá em todos os Macs.

Conecte a REV1 e abra a **cópia**, por exemplo:

```bash
open "$HOME/Applications/rekordbox REV1 6.8.5.app"
```

Confira reconhecimento, áudio, PLAY, CUE, pads, LEDs, jogs e FX. Para um diagnóstico somente de leitura, execute `python3 diagnostico.py` na pasta `macos`. Ele informa versão, modelo, compatibilidade do executável e assinatura local; o resultado não contém o número de série USB. Se a verificação ou abertura falhar, compartilhe a mensagem de erro e a saída do diagnóstico para investigação.

### Cópia experimental com pads de stems

Na pasta clonada, atualize os arquivos com `git pull`. Feche o rekordbox e, na pasta `macos`, execute:

```bash
python3 install.py --stems --check
python3 install.py --stems
open "$HOME/Applications/rekordbox REV1 Stems 6.8.5.app"
```

Isso cria uma segunda cópia, sem substituir a cópia REV1 existente. No modo **Sampler**, os pads 1, 2 e 3 são mapeados para **DRUMS**, **VOCAL** e **INST**; os outros pads do modo Sampler e suas funções com SHIFT são removidos desse perfil. Os outros modos do mapeamento são preservados. O rekordbox 6.8.5 contém os identificadores dessas três funções, mas **o acionamento, os LEDs e a sincronização com os botões da tela ainda não foram verificados na REV1 com macOS**. Teste com uma faixa carregada e relate o resultado; se os LEDs ou as funções não responderem, não os considere validados.

O mapeamento pessoal REV1 é compartilhado entre as cópias do rekordbox. Se ele já existir, o instalador cria um backup `DDJ-REV1.midi.csv.before-rev1-*.backup` e instala o perfil de stems nesse local, portanto a cópia REV1 anterior também poderá usar o novo perfil. Para desfazer essa troca, feche o rekordbox e restaure o backup como `DDJ-REV1.midi.csv` na mesma pasta. O aplicativo REV1 Stems pode ser removido separadamente.

### Cópia experimental com o perfil completo (paridade com o Windows)

O objetivo é o Mac ter as mesmas funções do launcher do Windows. Por enquanto só a parte que depende apenas do mapeamento está portada, e **nenhuma delas foi testada no Mac**:

```bash
python3 install.py --completo --check
python3 install.py --completo
open "$HOME/Applications/rekordbox REV1 Completo 6.8.5.app"
```

O primeiro comando não altera nada e lista o que seria aplicado. O instalador lê no executável original a lista de funções de mapeamento que o rekordbox 6.8.5 declara e só troca o que ele conhece; o restante aparece como `NAO aplicado`. Ele cria **`~/Applications/rekordbox REV1 Completo 6.8.5.app`** e, como nas outras cópias, substitui o mapeamento pessoal REV1 depois de salvar um backup.

| Função no Windows | Situação no Mac |
|---|---|
| AUTO LOOP com o tamanho do programa (`AutoLoop`) | No perfil completo, se o 6.8.5 declarar a função |
| Botão SAMPLER abre o modo STEMS (`Stems`) | No perfil completo, se o 6.8.5 declarar a função |
| Pads 1 a 4 do Sampler = DRUMS, VOCAL, INST, BASS | No perfil completo; BASS só se o 6.8.5 declarar `ActivePartBass`. Os pads 5 a 8 e as funções com SHIFT continuam no sampler, como no Windows |
| SYNC no estilo Serato, segurar SYNC = Master | Pendente: depende de interceptar o MIDI dentro do rekordbox do Mac |
| FX 1–3 selecionam e a alavanca aplica | `bash fx-no-mac.command` (adaptador pelo Frida na cópia de diagnóstico); **não testado no Mac** |
| MASTER CUE e CUE dos quatro decks no fone | Pendente: exige localizar o mixer de fone no executável do Mac |
| Ganho extra do master | Pendente: exige localizar o volume do master no executável do Mac |
| Jogs dos decks 3 e 4 | Pendente: o diagnóstico mostrou os processadores ausentes nos decks 3/4; falta localizar como criá-los |

O adaptador de FX usa só os dois pontos de MIDI do 6.8.5 já observados neste Mac (entrada `0x150dd60`, saída `0x1bdecc0`). Os itens pendentes usam endereços internos que só valem para o executável do Windows 7.2.14. Para portá-los é preciso analisar o executável Intel do 6.8.5, que não é distribuído neste repositório, e depois testar no Mac com o Frida, que neste Mac só anexou à cópia de diagnóstico com `--debug` e `sudo`.

### Diagnóstico dos jogs no Mac

Se a cópia abrir e a REV1 for reconhecida, o diagnóstico abaixo ajuda a adaptar os jogs 3/4 para o motor específico do macOS. Ele observa temporariamente quais decks recebem eventos de giro e toque e se existe um processador associado; **não ativa a correção**. Com a cópia aberta e a REV1 conectada, no Terminal dentro da pasta `macos` execute:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install frida==16.5.9
.venv/bin/python diagnostico_jogs.py
```

Durante os 45 segundos seguintes, selecione cada deck e toque e gire seu jog. Envie a saída exibida, inclusive qualquer erro. O programa usa instrumentação temporária no processo e não grava ou modifica o mapeamento; a conexão pode ser recusada pelas permissões ou pela assinatura do macOS. Seu resultado é necessário para verificar se a ausência dos processadores observada no Windows também ocorre no Mac.

Se estiver usando a cópia REV1 Stems, acrescente `--stems` ao último comando: `.venv/bin/python diagnostico_jogs.py --stems`.

### Diagnóstico de FX e LEDs dos stems

Para investigar a diferença entre o perfil de FX do Windows e o Mac e a inversão dos LEDs de stems, feche outros aplicativos MIDI, conecte apenas a REV1, abra a cópia REV1 Stems e, na pasta `macos`, execute:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install frida==16.5.9
.venv/bin/python diagnostico_fx_led.py
```

Durante os 90 segundos de observação, selecione primeiro Sampler e pressione cada um dos três pads de stems duas vezes; depois teste os três botões FX, a alavanca e o controle de depth de cada lado, e os controles de master e fone. Envie a saída do Terminal e informe o que aconteceu em cada teste. O diagnóstico observa temporariamente mensagens MIDI limitadas a esses controles e inclui nomes das portas MIDI; não muda o perfil. As correções ainda dependem do resultado e de testes no Mac.

`macos/fx_profile.js` contém a lógica de FX do Mac, que reutiliza a máquina de seleção do Windows (`windows/rev1_fx_cue_state.js`); `macos/fx_serato_hook.js` é o adaptador que a liga ao MIDI do rekordbox 6.8.5 e `macos/fx_serato.py` o carrega. Veja "FX no estilo Serato" acima.

No Python 3.7, a versão `17.25.2` do Frida apresentou erro ao importar `Literal`. O comando acima troca o Frida dentro da `.venv` pela versão `16.5.9`, que fornece compatibilidade com Python 3.7; não é necessário recriar a `.venv`. Se a instalação ou o diagnóstico falhar, envie a mensagem completa.

Se o diagnóstico apresentar `unable to access process` mesmo como administrador, é possível preparar uma cópia separada com a permissão `com.apple.security.get-task-allow`, preservando as permissões de assinatura existentes:

```bash
# Feche o rekordbox primeiro, depois execute na pasta macos:
python3 preparar_diagnostico.py
open "$HOME/Applications/rekordbox REV1 Diagnostico 6.8.5.app"
sudo env HOME="$HOME" "$PWD/.venv/bin/python" diagnostico_fx_led.py --debug
```

O comando usa como origem a cópia REV1 instalada (a do perfil completo, se existir; senão a Stems; senão a básica), verifica essa cópia, cria `rekordbox REV1 Diagnostico 6.8.5.app` separadamente, assina e verifica a nova cópia. Ela utiliza as mesmas configurações e biblioteca do rekordbox e pode ser apagada quando não for mais necessária. `get-task-allow` pode permitir a conexão, mas a autorização depende também das proteções do macOS; se falhar, compartilhe a mensagem. Não é necessário alterar o SIP para executar esses comandos.

Para registrar também os jogs na cópia de diagnóstico, use `sudo env HOME="$HOME" "$PWD/.venv/bin/python" diagnostico_jogs.py --debug`. O diagnóstico MIDI agora observa por padrão 90 segundos e também registra os controles de depth, master, volume de fone e CUE; `--seconds 120` permite mais tempo. O registro limita-se às mensagens MIDI observadas pelo aplicativo e não mede volume de áudio nem comprova que o hardware recebeu ou executou uma ação.

### Teste experimental de inversão dos LEDs de stems

Com a cópia de diagnóstico aberta, a REV1 conectada e Frida instalado como acima, execute na pasta `macos`:

```bash
sudo env HOME="$HOME" "$PWD/.venv/bin/python" corrigir_led_stems.py
```

Mantenha o Terminal aberto. O teste altera temporariamente, dentro do processo, as mensagens de saída dos LEDs dos pads 1–3 de stems destinadas à porta `DDJ-REV1`. Teste os três pads em cada lado, com uma faixa carregada; confira áudio e LEDs ao ativar e desativar cada parte. O estado inicial do LED pode não mudar até o próximo envio MIDI. Encerre com Ctrl+C ou fechando o rekordbox. A inversão é experimental e ainda não foi verificada em hardware; não inclui correção de FX, jogs, master ou fone.

### Remover no macOS

Feche o rekordbox e remova `~/Applications/rekordbox REV1 6.8.5.app`. Caso um mapeamento pessoal anterior tenha sido substituído, restaure o arquivo `DDJ-REV1.midi.csv.before-rev1-*.backup` para `DDJ-REV1.midi.csv` na mesma pasta. O aplicativo original continua disponível.

## Windows — rekordbox 7.2.14 x64

### Instalar

1. Instale o rekordbox 7.2.14 original no caminho padrão `C:\Program Files\rekordbox\rekordbox 7.2.14` e o Python 3 de 64 bits. Baixe e extraia o repositório completo.
2. Feche o rekordbox. Abra o **Prompt de Comando como administrador** e entre na pasta `windows` do repositório extraído, por exemplo `cd /d "C:\caminho\rekordbox_for_everyone-main\windows"`.
3. Execute:

   ```bat
   py -3 -m pip install -r requirements.txt
   py -3 install.py --check
   py -3 install.py
   ```

O instalador exige o executável original exato, salva `rekordbox.exe.bak_REV1`, altera o executável e instala o CSV. Se houver um CSV de sistema diferente ou um backup inesperado, ele interrompe para preservar os arquivos existentes. A modificação invalida a assinatura original do executável. Ela troca as referências à FLX4 pela REV1 nessa instalação, afetando o uso de uma FLX4 real.

### Usar

1. Com a REV1 conectada e o rekordbox fechado, execute **`windows\iniciar.cmd`** e mantenha a janela aberta. Não abra pelo ícone normal: o launcher aplica a correção USB, o perfil FX/CUE/SYNC em memória e ajusta o mapeamento pessoal.
2. Os jogs dos decks 3 e 4 são ativados pelo próprio launcher alguns segundos depois de a REV1 ser reconhecida; a janela mostra `Jogs 3/4: ativos` ou o motivo da falha após quatro tentativas. Se a REV1 for reconectada com o rekordbox aberto, o launcher tenta ativá-los de novo. `windows\ativar-jogs-3-4.cmd` continua disponível para ativar manualmente em um rekordbox já aberto pelo launcher.
3. As alterações em memória não sobrevivem ao encerramento do rekordbox; abra sempre pelo `iniciar.cmd`.

Ao iniciar, o launcher troca a função de alguns controles no mapeamento pessoal (com backup `DDJ-REV1.before-fx-cue-*.backup`); linhas ausentes ou personalizadas não são alteradas e aparecem como aviso na janela:

* **AUTO LOOP** passa a usar a função `AutoLoop`: liga e desliga o loop com o tamanho mostrado no rekordbox, em vez de sempre criar 4 batidas.
* **Botão SAMPLER**: passa a abrir o modo de pads **STEMS** do rekordbox (função `Stems`, a mesma do botão STEMS da DDJ-GRV6) em vez do modo Sampler.
* **Modo Sampler, pads 1 a 4**: ligam e desligam as partes **DRUMS**, **VOCAL**, **INST** e **BASS** da faixa (stems). Os pads 5 a 8 e as funções com SHIFT continuam no sampler.
* **SYNC no estilo Serato**: SYNC apenas liga o sync e SHIFT+SYNC apenas desliga. O launcher decide pelo LED de SYNC que o rekordbox envia à controladora; se esse LED não for observado, SYNC volta a alternar. Segurar SYNC define o deck como Master e não troca mais o Tempo Range, que deixa de ter botão na REV1.
* **CUE de fone dos decks 3 e 4** agora também atualiza a mistura do fone quando MASTER CUE está ligado.

* **Ganho extra do master**: o launcher soma **+12 dB** ao ganho do master dentro do motor do rekordbox. Com a REV1, o log mostrou a curva de volume por software desligada (`curva do knob ativa=0`), isto é, o motor aplicava 0 dB fixos e passa a aplicar +12 dB; o knob MASTER LEVEL continua atuando como antes. Para outro valor, defina a variável de ambiente `REV1_MASTER_BOOST_DB` antes de abrir o `iniciar.cmd` (de `0`, que desliga, até `12`, que é o padrão e o limite). Mais ganho também significa chegar antes ao limite: acompanhe o medidor do master no rekordbox e reduza se houver distorção. A janela mostra `Master: ganho extra de +12 dB aplicado` ou o motivo da recusa. O ganho permanece até o rekordbox ser fechado, mesmo que a janela do launcher seja encerrada antes.

Em 10/12/2026 o proprietário testou na REV1 e relatou que **AUTO LOOP, os jogs 3/4 ativados pelo launcher e o fone** funcionaram. Depois, com o botão SAMPLER no modo STEMS e o ganho em +12 dB, relatou que funcionou, mas os stems mostraram a mensagem de falta de memória descrita abaixo. O SYNC no estilo Serato não teve resultado relatado; no log as decisões saíram como planejado.

**Stems e memória.** A mensagem `The STEMS function is unavailable since there is not enough free space in the memory` vem de uma checagem do próprio rekordbox 7.2.14, não do launcher: ele só separa a faixa se a memória RAM disponível for maior que a soma de 10% da RAM instalada (20% em máquinas com menos de 10 GB), 140 MB e o espaço da própria faixa. Num computador de 16 GB isso dá cerca de 2 GB livres; feche navegador e outros programas pesados antes de usar os stems. A janela do launcher registra cada decisão de SYNC, o nível do master e do fone dentro do motor e avisa se os knobs MASTER LEVEL e HEADPHONES LEVEL enviam MIDI, para ajudar na conferência.

O perfil FX/CUE permite selecionar um efeito com um toque ou vários com botões simultâneos; a alavanca aplica os efeitos selecionados. SHIFT + FX 2/3 ajusta o beat dos três slots do lado correspondente. A lógica de mixer de fone foi observada em memória, mas a escuta final e todas as combinações de efeitos ainda requerem confirmação física. Mapeamentos pessoais são preservados em backup antes das entradas adicionais necessárias serem acrescentadas.

### Restaurar no Windows

Feche o rekordbox e os launchers. Restaure o backup `rekordbox.exe.bak_REV1` como `rekordbox.exe` na pasta de instalação (é necessária permissão de administrador). Se desejar, restaure também o backup pessoal `DDJ-REV1.before-fx-cue-*.backup` para `DDJ-REV1.midi.csv` em `%APPDATA%\Pioneer\rekordbox6\MidiMappings`. A reinstalação oficial do rekordbox é outra forma de restaurar o aplicativo.

## Como funciona

No macOS, o instalador copia o app, altera o nome e os identificadores USB em locais verificados do binário Intel, instala o mapeamento e assina a cópia localmente. No Windows, o instalador substitui o nome do controlador no executável verificado; o launcher usa Frida para corrigir a consulta USB em memória e aplicar o comportamento de FX/CUE. O auxiliar de jogs identifica o mapa ativo, valida seus objetos e associa temporariamente processadores nativos aos decks 3 e 4. Os endereços e layouts são específicos dos builds analisados.

SHA-256 do executável original aceito:

* macOS 6.8.5.0002: `ba9a80ea5fdb01f1981d8b05cc6b35c9b9bd480919aab58184ea3c89b90f50c5`
* Windows 7.2.14: `f6359b6b3553e5f81e55444b28b7b56aa6f80f7bb7eb88f3c84d865d821ad5a9`

## Testes de desenvolvimento

Na pasta `macos`, execute `python3 -m unittest -v test_install.py test_diagnostico_jogs.py test_preparar_diagnostico.py test_fx_serato.py`; com Node.js, `node test_fx_profile.js`, `node test_fx_serato_hook.js` e `node test_stems_led.js`. Na pasta `windows`, com Frida instalado, execute `py -3 -m unittest -v test_rev1_fx_cue_launcher.py test_activate_jogs.py`; com Node.js, execute `node test_rev1_fx_cue_state.js`, `node test_rev1_headphone_hook.js`, `node test_rev1_master_boost.js` e `node test_jog34_live_trial.js jog34_live_trial.js`. Esses testes não substituem os testes com o aplicativo e o hardware reais.
