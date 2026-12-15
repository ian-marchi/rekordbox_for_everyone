#!/bin/bash
# Instalacao em um passo da copia "rekordbox REV1 Integrado 6.8.5": FX no estilo Serato,
# MASTER CUE no fone, jogs dos decks 3 e 4, SYNC e ganho do master ja ligados sempre que
# essa copia abrir. Depois de instalar nao ha comando nenhum: e so abrir o aplicativo.
# Nada e baixado, criado, movido ou encerrado sem uma confirmacao.
# Uso: duplo clique neste arquivo no Finder (ou, no Terminal: bash instalar-no-mac.command)
cd "$(dirname "$0")" || exit 1
source ./comum.sh
REPORT="$PWD/relatorio-mac.txt"
APP="$HOME/Applications/rekordbox REV1 Integrado 6.8.5.app"
LOG="$HOME/Library/Logs/rekordbox-rev1.log"
exec > >(tee "$REPORT") 2>&1

finish() {
  echo
  echo "Relatorio salvo em: $REPORT"
  echo "Envie o texto desse arquivo junto com o que aconteceu no teste."
  sleep 1
  exit "$1"
}

echo "=== REV1 no Mac, copia integrada: $(date '+%Y-%m-%d %H:%M:%S')"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 nao encontrado. Instale o Python 3 e execute novamente."
  finish 1
fi
if pgrep -x rekordbox >/dev/null 2>&1; then
  echo "Ha um rekordbox aberto. Feche-o (menu rekordbox > Quit) e execute este arquivo de novo."
  finish 1
fi

echo
echo "=== 1. Diagnostico (somente leitura)"
python3 diagnostico.py
echo "codigo de saida: $?"

if [ -d "$APP" ]; then
  echo
  echo "=== 2. A copia integrada ja existe"
  if confirm "Trocar pela versao desta pasta? (a copia atual vai para o Lixo)"; then
    OLD="$HOME/.Trash/rekordbox REV1 Integrado 6.8.5 (anterior $(date '+%Y%m%d-%H%M%S')).app"
    if ! mv "$APP" "$OLD"; then
      echo "Nao foi possivel mover a copia atual para o Lixo."
      finish 1
    fi
    echo "Copia anterior movida para o Lixo: $OLD"
  fi
fi

if [ ! -d "$APP" ]; then
  echo
  echo "=== 3. Verificacao (somente leitura)"
  if ! python3 install.py --integrado --check; then
    echo "A verificacao falhou; nada foi instalado."
    finish 1
  fi
  echo
  echo "=== 4. Instalacao"
  echo "Sera criada uma copia separada do rekordbox em: $APP"
  echo "O rekordbox original nao e alterado. Um mapeamento pessoal REV1 existente recebe"
  echo "backup antes de ser substituido. Na primeira vez, o Frida Gadget 16.5.9 (19 MB) e"
  echo "baixado de github.com/frida e conferido antes de ser usado."
  if ! confirm "Instalar agora?"; then
    echo "Instalacao nao realizada."
    finish 0
  fi
  if ! python3 install.py --integrado --baixar-gadget; then
    echo "A instalacao falhou."
    finish 1
  fi
fi

echo
echo "=== 5. Abrir"
echo "Daqui em diante basta abrir 'rekordbox REV1 Integrado 6.8.5' na pasta Aplicativos do"
echo "seu usuario (Finder > Ir > Pasta Pessoal > Applications); pode arrastar para o Dock."
if confirm "Conecte a REV1. Abrir a copia integrada agora?"; then
  if ! preparar_abertura; then
    finish 1
  fi
  open "$APP"
  echo "codigo de saida do open: $?"
  echo
  echo "Espere o rekordbox terminar de abrir, carregue musicas e teste na controladora:"
  echo "  - FX: apertar 1, 2 ou 3 so acende o botao; puxar a alavanca liga o efeito"
  echo "  - FX: dois botoes juntos selecionam os dois; apertar de novo o unico aceso apaga"
  echo "  - MASTER CUE: o botao acende e o master aparece no fone; CUE dos canais continua"
  echo "  - jogs dos decks 3 e 4 (botoes DECK 3 e DECK 4)"
  echo "  - SYNC liga, SHIFT+SYNC desliga; volume do master; AUTO LOOP; pads de stems"
  echo "Se o rekordbox mostrar uma mensagem de erro, copie o texto."
  printf 'Depois de testar, pressione Enter aqui para juntar o registro ao relatorio... '
  read -r _
  echo
  echo "Processos do rekordbox neste momento:"
  processos_rekordbox || echo "nenhum"
  echo
  echo "=== 6. Registro do agente REV1 ($LOG)"
  if [ -f "$LOG" ]; then
    cat "$LOG"
  else
    echo "O arquivo nao existe: o agente nao foi carregado nesta abertura."
  fi
fi
finish 0
