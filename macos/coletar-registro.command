#!/bin/bash
# Junta em um arquivo de texto o registro que o agente REV1 grava a cada abertura da copia
# "rekordbox REV1 Integrado 6.8.5". Somente leitura; nada e alterado no rekordbox.
# Uso: duplo clique neste arquivo no Finder depois de testar na controladora.
cd "$(dirname "$0")" || exit 1
source ./comum.sh
OUT="$PWD/registro-rev1.txt"
{
  echo "=== Registro do agente REV1: $(date '+%Y-%m-%d %H:%M:%S')"
  for name in rekordbox-rev1.log rekordbox-rev1.anterior.log; do
    echo
    echo "--- $HOME/Library/Logs/$name"
    if [ -f "$HOME/Library/Logs/$name" ]; then
      cat "$HOME/Library/Logs/$name"
    else
      echo "(nao existe)"
    fi
  done
  echo
  echo "--- Processos do rekordbox neste momento"
  processos_rekordbox || echo "nenhum"
} > "$OUT" 2>&1
echo "Registro salvo em: $OUT"
echo "Envie o texto desse arquivo junto com o que aconteceu no teste."
open -e "$OUT"
