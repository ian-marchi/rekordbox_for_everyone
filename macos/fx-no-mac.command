#!/bin/bash
# FX no estilo Serato na REV1 (rekordbox 6.8.5 no Mac): os botoes FX 1-3 selecionam e a
# alavanca aplica. Vale enquanto este Terminal ficar aberto. Nada e baixado, criado ou
# encerrado sem uma confirmacao.
# Uso: no Terminal, dentro da pasta macos:  bash fx-no-mac.command
cd "$(dirname "$0")" || exit 1
source ./comum.sh
DIAG="$HOME/Applications/rekordbox REV1 Diagnostico 6.8.5.app"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 nao encontrado. Instale o Python 3 e execute novamente."
  exit 1
fi

echo "=== 1. Frida (ferramenta que liga o adaptador ao rekordbox)"
if .venv/bin/python -c 'import frida' >/dev/null 2>&1; then
  echo "Ja instalado na pasta .venv."
else
  echo "O Frida 16.5.9 sera baixado da internet (pypi.org) para a pasta .venv deste projeto."
  if ! confirm "Baixar e instalar agora?"; then
    exit 0
  fi
  if ! { python3 -m venv .venv && .venv/bin/python -m pip install frida==16.5.9; }; then
    echo "A instalacao do Frida falhou."
    exit 1
  fi
fi

echo
echo "=== 2. Copia de diagnostico (a unica em que o Frida conseguiu conectar neste Mac)"
if [ -d "$DIAG" ]; then
  echo "Ja existe: $DIAG"
elif pgrep -x rekordbox >/dev/null 2>&1; then
  echo "Feche o rekordbox para criar a copia de diagnostico e rode este script de novo."
  exit 1
else
  echo "Sera criada uma copia separada a partir da copia REV1 ja instalada."
  if ! confirm "Criar agora?"; then
    exit 0
  fi
  if ! python3 preparar_diagnostico.py; then
    echo "Nao foi possivel criar a copia de diagnostico. Se ainda nao ha copia REV1,"
    echo "rode antes: bash testar-no-mac.command"
    exit 1
  fi
fi

echo
echo "=== 3. Abrir o rekordbox"
if pgrep -x rekordbox >/dev/null 2>&1; then
  echo "Ja ha um rekordbox aberto; ele precisa ser a copia de diagnostico."
else
  if ! preparar_abertura; then
    exit 1
  fi
  if ! confirm "Conecte a REV1. Abrir a copia de diagnostico agora?"; then
    exit 0
  fi
  open "$DIAG"
  echo "Espere o rekordbox terminar de abrir e reconhecer a REV1."
  printf 'Depois pressione Enter aqui para continuar... '
  read -r _
fi

echo
echo "=== 4. Ligar os FX no estilo Serato"
echo "O macOS vai pedir a senha deste Mac (sudo). Digite-a somente aqui no Terminal;"
echo "ela nao aparece na tela e nao deve ser enviada a ninguem."
sudo env HOME="$HOME" "$PWD/.venv/bin/python" fx_serato.py "$@"
