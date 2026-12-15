#!/bin/bash
# Passo unico de teste no Mac: diagnostico, verificacao e instalacao da copia
# "rekordbox REV1 Completo 6.8.5". Nada e alterado sem uma confirmacao.
# Uso: no Terminal, dentro da pasta macos:  bash testar-no-mac.command
cd "$(dirname "$0")" || exit 1
source ./comum.sh
REPORT="$PWD/relatorio-mac.txt"
APP="$HOME/Applications/rekordbox REV1 Completo 6.8.5.app"
exec > >(tee "$REPORT") 2>&1

finish() {
  echo
  echo "Relatorio salvo em: $REPORT"
  echo "Envie o texto desse arquivo junto com o que aconteceu no teste."
  sleep 1
  exit "$1"
}

echo "=== Teste REV1 no Mac: $(date '+%Y-%m-%d %H:%M:%S')"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 nao encontrado. Instale o Python 3 e execute novamente."
  finish 1
fi

echo
echo "=== 1. Diagnostico (somente leitura)"
python3 diagnostico.py
echo "codigo de saida: $?"

if [ -d "$APP" ]; then
  echo
  echo "=== 2. A copia Completo ja existe; a instalacao sera pulada."
  echo "Para reinstalar, feche o rekordbox e mova para o Lixo: $APP"
else
  echo
  echo "=== 2. Verificacao do perfil completo (somente leitura)"
  if ! python3 install.py --completo --check; then
    echo "A verificacao falhou; nada foi instalado."
    finish 1
  fi
  echo
  echo "=== 3. Instalacao"
  echo "Sera criada uma copia separada do rekordbox; o original nao e alterado."
  echo "Um mapeamento pessoal REV1 existente recebe backup antes de ser substituido."
  if ! confirm "Instalar agora?"; then
    echo "Instalacao nao realizada."
    finish 0
  fi
  if ! python3 install.py --completo; then
    echo "A instalacao falhou."
    finish 1
  fi
fi

echo
echo "=== 4. Abrir"
if confirm "Conecte a REV1. Abrir a copia Completo agora?"; then
  if ! preparar_abertura; then
    finish 1
  fi
  open "$APP"
  echo "codigo de saida do open: $?"
  echo
  echo "Espere o rekordbox terminar de abrir ou mostrar uma mensagem de erro."
  printf 'Depois pressione Enter aqui para registrar o que ficou aberto... '
  read -r _
  echo
  echo "Processos do rekordbox neste momento:"
  processos_rekordbox || echo "nenhum"
  echo
  echo "Teste na controladora e anote o que funciona e o que nao funciona:"
  echo "  - o rekordbox abriu sem mensagem de erro (se houve, copie o texto)"
  echo "  - a REV1 e reconhecida e ha audio"
  echo "  - AUTO LOOP liga/desliga com o tamanho mostrado no rekordbox"
  echo "  - o botao SAMPLER abre o modo STEMS na tela"
  echo "  - pads 1 a 4 nesse modo: DRUMS, VOCAL, INST, BASS (e os LEDs)"
  echo "  - PLAY, CUE, jogs dos decks 1 e 2, fone"
  echo "FX no estilo Serato, MASTER CUE, jogs 3/4 e SYNC ficam na copia integrada,"
  echo "que nao precisa de comandos: duplo clique em instalar-no-mac.command"
fi
finish 0
