#!/usr/bin/env bash
# TubeVault unter Linux und auf dem Mac einrichten, starten und aktualisieren (Windows: einrichten.ps1). Braucht nur
# Docker mit Compose. Schritte und Proben des Betriebs auf dem Pi stehen in HANDBUCH.md.
#
#   ./einrichten.sh                                       legt beim ersten Mal die .env (aus .env.example) und die Ordner
#                                                         an, baut und startet. Läuft TubeVault schon, sichert es vorher
#                                                         die Datenbank: derselbe Aufruf aktualisiert nach git pull
#   ./einrichten.sh --neu                                 wie oben, legt aber bewusst eine neue, leere Datenbank an,
#                                                         obwohl hier schon eine eingerichtet war
#   ./einrichten.sh --probe --ziel DIR --port-versatz N   Probelauf des Handbuchs: Backend und Oberfläche aus DIR mit
#                                                         einer .env, deren Ordner in DIR liegen, eigenen Namen, Backend
#                                                         abgeschottet, Port der Oberfläche um N verschoben und nur an
#                                                         127.0.0.1 (deploy/probelauf.compose.yml)
#   ./einrichten.sh --probe --ziel DIR --abbauen          entfernt Container, Netze und die gebauten Abbilder
set -euo pipefail
HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WARTEN_S=240
PROBE_COMPOSE=(-f docker-compose.yml -f deploy/probelauf.compose.yml)
ORDNER_INDEX=(data thumbnails avatars metadata banners subtitles nachvertoner)
ORDNER_MEDIEN=(videos audio exports)
# Datenordner, die frühere Fassungen fest eingetragen hatten (bis 2.77 stand der Index in docker-compose.yml)
FRUEHERER_INDEX=/mnt/data/tubevault
FRUEHERE_MEDIEN=/mnt/tb26/tubevault

abbruch() { echo "" >&2; printf '%s\n' "$@" >&2; exit 1; }

docker_pruefen() {
  command -v docker >/dev/null 2>&1 || abbruch "Docker fehlt. Auf dem Mac Docker Desktop installieren, unter Linux die Docker Engine mit dem Compose-Plugin."
  docker compose version >/dev/null 2>&1 || abbruch "Docker ist da, aber ohne Compose (docker compose). Bitte das Compose-Plugin nachinstallieren."
  docker info >/dev/null 2>&1 || abbruch "Docker antwortet nicht. Läuft es? Auf dem Mac Docker Desktop starten; unter Linux den Dienst starten und prüfen, ob der Benutzer in der Gruppe docker ist."
}

# Ohne .env die Vorlage nehmen, aber nie an vorhandenen Daten einer früheren Fassung vorbei
env_anlegen() {
  [ -f "$KLON/.env" ] && return 0
  if [ -f "$FRUEHERER_INDEX/data/db/tubevault.db" ]; then
    abbruch "Unter $FRUEHERER_INDEX liegt schon eine Datenbank von TubeVault, aber die .env fehlt." \
      "Damit sie weiter benutzt wird, die .env neben docker-compose.yml anlegen und die bisherigen Ordner eintragen:" \
      "  TUBEVAULT_INDEX=$FRUEHERER_INDEX" "  TUBEVAULT_MEDIEN=$FRUEHERE_MEDIEN   (Ordner mit videos und audio)" "Danach ./einrichten.sh noch einmal aufrufen."
  fi
  cp "$KLON/.env.example" "$KLON/.env"
  echo ".env angelegt. Daten kommen nach $(ordner_wert TUBEVAULT_INDEX) und $(ordner_wert TUBEVAULT_MEDIEN)"
}

# Bis 2.110 standen Nachvertoner und Hausstelle in docker-compose.yml; wer sie nutzt, bekommt die Zusatzdatei dazu
hausdienste_nachtragen() {
  if [ -n "$(env_wert NACHVERTONER_CA)" ] && [ -z "$(env_wert COMPOSE_FILE)" ]; then
    [ -z "$(tail -c 1 "$KLON/.env")" ] || echo >> "$KLON/.env"
    echo "COMPOSE_FILE=docker-compose.yml:deploy/hausdienste.compose.yml" >> "$KLON/.env"
    echo "Eigene Dienste erkannt: COMPOSE_FILE in der .env ergänzt (deploy/hausdienste.compose.yml)"
  fi
}

# Ordner, die docker-compose.yml einhängt, unter Index und Medien aus der .env von $KLON
ordner_anlegen() {
  local index medien o
  index="$(ordner_wert TUBEVAULT_INDEX)"
  medien="$(ordner_wert TUBEVAULT_MEDIEN)"
  if [ -z "$index" ] || [ -z "$medien" ]; then
    echo "TUBEVAULT_INDEX und TUBEVAULT_MEDIEN fehlen in $KLON/.env (Vorlage .env.example)" >&2
    return 1
  fi
  for o in "${ORDNER_INDEX[@]}"; do mkdir -p "$index/$o"; done
  for o in "${ORDNER_MEDIEN[@]}"; do mkdir -p "$medien/$o"; done
  untertitel_uebernehmen "$index/subtitles" "$medien/subtitles"
  datenbank_vorbereiten "$index/data/db"
}

# Bis 2.96 lagen die Untertitel bei den Medien, seitdem beim Index: einmal kopieren, das Alte bleibt liegen
untertitel_uebernehmen() {
  [ -d "$2" ] && [ -n "$(ls -A "$2" 2>/dev/null)" ] && [ -z "$(ls -A "$1" 2>/dev/null)" ] || return 0
  echo "Untertitel einer früheren Fassung übernehmen: $2 nach $1"
  cp -Rp "$2/." "$1/"
}

# Lief TubeVault hier schon? Das sagt der Merker dieses Skripts, bei älteren Einrichtungen die Merkdatei des Backends,
# die Anmeldedaten oder ein vorhandener Container. Ein Probelauf fängt immer neu an
schon_eingerichtet() {
  local spur
  [ "$probe" = 0 ] || return 1
  for spur in .eingerichtet datenbank.json cookies.txt; do
    [ -f "$KLON/config/$spur" ] && return 0
  done
  docker container inspect tubevault-backend >/dev/null 2>&1
}

# TubeVault legt nie von selbst eine neue Datenbank an (NETZ-28); bei der ersten Einrichtung erlaubt es die Marke genau
# einmal, das Backend entfernt sie nach dem ersten Start. War hier schon eine eingerichtet, fehlt meist ein Laufwerk
datenbank_vorbereiten() {
  [ -f "$1/tubevault.db" ] && return 0
  if [ "$neu" = 0 ] && schon_eingerichtet; then
    abbruch "Die Datenbank fehlt: $1/tubevault.db" \
      "TubeVault war hier schon eingerichtet. Ist die Platte eingehängt, und stimmen die Ordner in der .env?" \
      "Nur wenn wirklich leer neu angefangen werden soll: ./einrichten.sh --neu"
  fi
  mkdir -p "$1"
  touch "$1/.neu-einrichten"
  echo "Keine Datenbank unter $1: TubeVault legt beim ersten Start eine neue an" >&2
}

# Vor jedem Aktualisieren eine Sicherung: Die neue Fassung stellt die Datenbank beim ersten Start um
datenbank_sichern() {
  local db ordner port antwort ziel
  db="$(ordner_wert TUBEVAULT_INDEX)/data/db/tubevault.db"
  [ -f "$db" ] || return 0
  ordner="$(ordner_wert TUBEVAULT_MEDIEN)/exports/backups"
  port="$(env_wert TUBEVAULT_BACKEND_PORT)"
  echo "Datenbank sichern, je nach Größe dauert das einige Minuten ..."
  if curl -sf -m 5 "http://127.0.0.1:${port:-8031}/api/system/health" >/dev/null 2>&1; then
    antwort="$(curl -sf -X POST "http://127.0.0.1:${port:-8031}/api/backup/create?anlass=ausrollen")" \
      || abbruch "Die Sicherung ist gescheitert, deshalb wurde nichts aktualisiert. Gründe nennt: docker logs tubevault-backend"
    echo "$antwort" | sed -n 's/.*"meldung" *: *"\([^"]*\)".*/\1/p'
  elif [ -z "$(find "$ordner" -name 'tubevault*.db' -newer "$db" 2>/dev/null | head -n 1)" ]; then
    # TubeVault steht: die Dateien selbst kopieren, samt noch nicht eingearbeiteter Änderungen (-wal). Im Container,
    # weil ihm die Ordner gehören
    ziel="vor-aktualisierung-$(date +%Y%m%d_%H%M%S)"
    (cd "$KLON" && docker compose run --rm --no-deps -T --entrypoint sh tubevault-backend -c \
      "mkdir -p /app/data/exports/backups/$ziel && cp /app/data/db/tubevault.db* /app/data/exports/backups/$ziel/") \
      || abbruch "Die Sicherung ist gescheitert, deshalb wurde nichts aktualisiert."
    echo "Gesichert: $ordner/$ziel"
  fi
}

warten_bis_bereit() {
  local ende=$(( $(date +%s) + WARTEN_S ))
  while [ "$(date +%s)" -lt "$ende" ]; do
    curl -sf -m 5 "$1/api/system/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

einrichten() {
  local port
  KLON="$HIER"
  # shellcheck source=scripts/umgebung.sh
  . "$KLON/scripts/umgebung.sh"
  docker_pruefen
  env_anlegen
  hausdienste_nachtragen
  mkdir -p "$KLON/config"
  datenbank_sichern
  ordner_anlegen
  cd "$KLON"
  docker compose up -d --build
  port="$(env_wert TUBEVAULT_FRONTEND_PORT)"
  warten_bis_bereit "http://127.0.0.1:${port:-8032}" \
    || abbruch "TubeVault antwortet nach $WARTEN_S s nicht. Gründe nennt: docker compose logs tubevault-backend"
  touch "$KLON/config/.eingerichtet"
  echo ""
  echo "TubeVault läuft: http://localhost:${port:-8032}"
}

# veröffentlichter Port der Oberfläche laut docker-compose.yml (er steht nur dort)
grundport() {
  docker compose -f "$1/docker-compose.yml" config --format json | python3 -c '
import json, sys
print(json.load(sys.stdin)["services"]["tubevault-frontend"]["ports"][0]["published"])'
}

probe_aufbauen() {
  local ziel="$1" versatz="$2" port
  KLON="$ziel"
  # shellcheck source=scripts/umgebung.sh
  . "$KLON/scripts/umgebung.sh"
  mkdir -p "$ziel/config"
  {
    echo "TUBEVAULT_INDEX=$ziel/index"
    echo "TUBEVAULT_MEDIEN=$ziel/medien"
  } > "$ziel/.env"
  ordner_anlegen
  port=$(( $(grundport "$ziel") + versatz ))
  echo "PROBE_PORT=$port" >> "$ziel/.env"
  cd "$ziel"
  if ! docker compose "${PROBE_COMPOSE[@]}" up -d --build --quiet-pull tubevault-backend tubevault-frontend; then
    docker compose "${PROBE_COMPOSE[@]}" logs --tail 40 >&2 || true
    return 1
  fi
  if warten_bis_bereit "http://127.0.0.1:$port"; then
    echo "ANTWORTET http://127.0.0.1:$port/api/system/health"
    return 0
  fi
  echo "TubeVault antwortet nach $WARTEN_S s nicht" >&2
  docker compose "${PROBE_COMPOSE[@]}" logs --tail 40 >&2 || true
  return 1
}

probe_abbauen() {
  [ -f "$1/.env" ] || return 0
  cd "$1"
  docker compose "${PROBE_COMPOSE[@]}" down --volumes --remove-orphans --rmi local
}

probe=0; abbauen=0; neu=0; ziel=""; versatz=""
while [ $# -gt 0 ]; do
  case "$1" in
    --probe) probe=1 ;;
    --abbauen) abbauen=1 ;;
    --neu) neu=1 ;;
    --ziel) ziel="${2:?--ziel braucht einen Ordner}"; shift ;;
    --port-versatz) versatz="${2:?--port-versatz braucht eine Zahl}"; shift ;;
    *) echo "unbekannte Angabe: $1" >&2; exit 2 ;;
  esac
  shift
done

if [ "$probe" = 0 ]; then
  einrichten
elif [ -z "$ziel" ] || [ ! -d "$ziel" ]; then
  echo "--probe braucht --ziel mit einem vorhandenen Ordner" >&2; exit 2
elif [ "$abbauen" = 1 ]; then
  probe_abbauen "$(cd "$ziel" && pwd)"
else
  probe_aufbauen "$(cd "$ziel" && pwd)" "${versatz:?--port-versatz fehlt}"
fi
