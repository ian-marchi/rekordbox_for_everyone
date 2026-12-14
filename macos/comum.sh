# Funcoes comuns aos scripts .command desta pasta (carregado com "source").

confirm() {
  printf '%s [s/N] ' "$1"
  read -r answer
  echo "resposta: $answer"
  [ "$answer" = "s" ] || [ "$answer" = "S" ]
}

# Processos cujo executavel comeca com "rekordbox" (o aplicativo, o rekordboxAgent e auxiliares).
processos_rekordbox() {
  ps -axo pid=,comm= | awk '{ line = $0; sub(/^ *[0-9]+ /, "", line); n = split(line, parts, "/");
    if (tolower(parts[n]) ~ /^rekordbox/) { print; found = 1 } } END { exit !found }'
}

# Antes de abrir uma copia: nenhum rekordbox aberto e nenhum rekordboxAgent sobrando.
# O agente continua aberto depois que o rekordbox fecha; hipotese a confirmar: um agente
# de outra copia causa "Communication with rekordboxAgent failed" na copia aberta depois.
preparar_abertura() {
  if pgrep -x rekordbox >/dev/null 2>&1; then
    echo "Ja ha um rekordbox aberto. Feche-o (menu rekordbox > Quit) e rode este script de novo."
    return 1
  fi
  local sobra
  sobra=$(processos_rekordbox)
  if [ -n "$sobra" ]; then
    echo "Ficou aberto um rekordboxAgent de uma execucao anterior:"
    echo "$sobra"
    echo "Se ele for de outra copia do rekordbox, a copia aberta agora pode mostrar"
    echo "'Communication with rekordboxAgent failed'."
    if confirm "Encerrar esse rekordboxAgent antes de abrir?"; then
      pkill -x rekordboxAgent
      sleep 3
      sobra=$(processos_rekordbox)
      if [ -n "$sobra" ]; then
        echo "Ainda aberto depois do pedido de encerramento:"
        echo "$sobra"
      else
        echo "rekordboxAgent encerrado."
      fi
    fi
  fi
  return 0
}
