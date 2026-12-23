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

# log_kuerzen DATEI hält das Log eines Zeitplans klein: über 5 MB bleiben die letzten 2 MB. Der Zeitplan schreibt mit >>
# weiter, deshalb wird die Datei an Ort und Stelle gekürzt und nicht ersetzt. (backend/app/services/log_files.py rechnet
# mit höchstens 20 MB für alle Skripte)
log_kuerzen() {
  local groesse rest
  groesse="$(wc -c < "$1" 2>/dev/null || echo 0)"
  [ "$groesse" -gt 5000000 ] || return 0
  rest="$(mktemp)"
  tail -c 2000000 "$1" | tail -n +2 > "$rest"
  cat "$rest" > "$1"
  rm -f "$rest"
}
