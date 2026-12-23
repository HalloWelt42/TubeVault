#!/usr/bin/env bash
# Werte aus der .env des Klons (dieselbe Datei, die docker compose liest), zum Einbinden mit ". scripts/umgebung.sh".
# Erwartet KLON (Ordner des Klons).

# env_wert NAME gibt den letzten Wert von NAME aus, ohne Anführungszeichen, oder nichts
env_wert() {
  sed -n "s/^$1=//p" "$KLON/.env" 2>/dev/null | tail -n 1 | tr -d "\"'\r" || true
}

# ordner_wert NAME wie env_wert, als ganzer Pfad: "./" und "../" gelten wie bei docker compose ab dem Klon
ordner_wert() {
  local wert basis="$KLON"
  wert="$(env_wert "$1")"
  wert="${wert#./}"
  while [ "${wert#../}" != "$wert" ]; do wert="${wert#../}"; basis="$(dirname "$basis")"; done
  case "$wert" in
    ""|/*) printf '%s' "$wert" ;;
    "~"/*) printf '%s' "$HOME/${wert#"~/"}" ;;
    *) printf '%s' "$basis/$wert" ;;
  esac
}
