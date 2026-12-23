<#
TubeVault unter Windows einrichten, starten und aktualisieren (Linux und Mac: einrichten.sh). Braucht nur Docker Desktop.

  powershell -ExecutionPolicy Bypass -File .\einrichten.ps1         legt beim ersten Mal die .env und die Ordner an, baut
                                                                    und startet. Läuft TubeVault schon, sichert es vorher
                                                                    die Datenbank: derselbe Aufruf aktualisiert nach git pull
  powershell -ExecutionPolicy Bypass -File .\einrichten.ps1 -Neu    legt bewusst eine neue, leere Datenbank an, obwohl
                                                                    hier schon eine eingerichtet war

Die Datenbank liegt unter Windows in einem Docker-Volume (deploy/datenbank-volume.compose.yml), alles andere in den
Ordnern aus der .env.
#>
param([switch]$Neu)
$ErrorActionPreference = 'Stop'
$Klon = $PSScriptRoot
$EnvDatei = Join-Path $Klon '.env'
$Merker = Join-Path $Klon 'config/.eingerichtet'
$WartenS = 240
$OrdnerIndex = 'data', 'thumbnails', 'avatars', 'metadata', 'banners', 'subtitles'
$OrdnerMedien = 'videos', 'audio', 'exports'

function Abbruch([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Red; exit 1 }

# Docker meldet Fortschritt auf dem Fehlerkanal; ob ein Aufruf gelang, sagt allein sein Rückgabewert
function Docker-Aufruf([string[]]$Angaben, [switch]$Still) {
    $vorher = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    if ($Still) { & docker @Angaben *> $null } else { & docker @Angaben 2>&1 | ForEach-Object { Write-Host "$_" } }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $vorher
    return $code -eq 0
}

function Env-Wert([string]$Name) {
    $zeile = Get-Content -Encoding UTF8 $EnvDatei | Where-Object { $_ -match "^$Name=" } | Select-Object -Last 1
    if ($zeile) { return $zeile.Substring($Name.Length + 1).Trim().Trim('"', "'") }
    return ''
}

# Zeilen ohne BOM anhängen: docker compose liest eine .env mit BOM falsch
function Env-Ergaenzen([string]$Zeile) {
    $text = [IO.File]::ReadAllText($EnvDatei)
    if ($text -and -not $text.EndsWith("`n")) { $text += "`n" }
    [IO.File]::WriteAllText($EnvDatei, $text + $Zeile + "`n", (New-Object Text.UTF8Encoding $false))
}

function Ordner-Wert([string]$Name) {
    $wert = Env-Wert $Name
    if (-not $wert) { Abbruch "$Name fehlt in $EnvDatei (Vorlage .env.example)" }
    if ([IO.Path]::IsPathRooted($wert)) { return $wert }
    return [IO.Path]::GetFullPath((Join-Path $Klon $wert))
}

function Bereit([string]$Adresse) {
    try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$Adresse/api/system/health").StatusCode -eq 200 }
    catch { return $false }
}

# Shell-Befehl im Abbild des Backends, mit allen eingehängten Ordnern
function Im-Container([string]$Befehl, [switch]$Still) {
    return Docker-Aufruf @('compose', 'run', '--rm', '--no-deps', '-T', '--entrypoint', 'sh', 'tubevault-backend', '-c', $Befehl) -Still:$Still
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Abbruch 'Docker fehlt. Bitte Docker Desktop installieren und starten.' }
if (-not (Docker-Aufruf @('compose', 'version') -Still)) { Abbruch 'Docker ist da, aber ohne Compose. Bitte Docker Desktop aktualisieren.' }
if (-not (Docker-Aufruf @('info') -Still)) { Abbruch 'Docker antwortet nicht. Bitte Docker Desktop starten und warten, bis es bereit ist.' }

Set-Location $Klon
if (-not (Test-Path $EnvDatei)) {
    Copy-Item (Join-Path $Klon '.env.example') $EnvDatei
    Write-Host ".env angelegt. Daten kommen nach $(Ordner-Wert 'TUBEVAULT_INDEX') und $(Ordner-Wert 'TUBEVAULT_MEDIEN')"
}
$index = Ordner-Wert 'TUBEVAULT_INDEX'
$medien = Ordner-Wert 'TUBEVAULT_MEDIEN'

# Datenbank ins Volume, außer jemand hat COMPOSE_FILE selbst gesetzt oder schon eine Datenbank im Ordner
if (-not (Env-Wert 'COMPOSE_FILE') -and -not (Test-Path (Join-Path $index 'data/db/tubevault.db'))) {
    Env-Ergaenzen 'COMPOSE_PATH_SEPARATOR=:'
    Env-Ergaenzen 'COMPOSE_FILE=docker-compose.yml:deploy/datenbank-volume.compose.yml'
}
if ((Env-Wert 'COMPOSE_FILE') -match 'datenbank-volume') {
    $volume = Env-Wert 'TUBEVAULT_DATENBANK_VOLUME'
    if (-not $volume) { $volume = 'tubevault-datenbank' }
    if (-not (Docker-Aufruf @('volume', 'create', $volume) -Still)) { Abbruch "Das Docker-Volume $volume lässt sich nicht anlegen." }
}

foreach ($o in $OrdnerIndex) { New-Item -ItemType Directory -Force (Join-Path $index $o) | Out-Null }
foreach ($o in $OrdnerMedien) { New-Item -ItemType Directory -Force (Join-Path $medien $o) | Out-Null }
New-Item -ItemType Directory -Force (Join-Path $Klon 'config') | Out-Null

# Vor jedem Aktualisieren eine Sicherung: Die neue Fassung stellt die Datenbank beim ersten Start um
$port = Env-Wert 'TUBEVAULT_BACKEND_PORT'
if (-not $port) { $port = '8031' }
$gesichert = $false
if (Bereit "http://127.0.0.1:$port") {
    Write-Host 'Datenbank sichern, je nach Größe dauert das einige Minuten ...'
    try {
        $lauf = Invoke-RestMethod -Method Post -TimeoutSec 3600 "http://127.0.0.1:$port/api/backup/create?anlass=ausrollen"
        Write-Host $lauf.meldung
        $gesichert = $true
    } catch { Abbruch 'Die Sicherung ist gescheitert, deshalb wurde nichts aktualisiert. Gründe nennt: docker logs tubevault-backend' }
}
if (-not $gesichert) {
    # Einzelne Anführungszeichen im Befehl: Windows PowerShell gibt doppelte nicht unverändert weiter
    $ziel = '/app/data/exports/backups/vor-aktualisierung-' + (Get-Date -Format 'yyyyMMdd_HHmmss')
    $db = '/app/data/db/tubevault.db'
    $neuere = "find /app/data/exports/backups -name 'tubevault*.db' -newer $db 2>/dev/null | grep -q ."
    if (-not (Im-Container "[ ! -f $db ] || $neuere || { mkdir -p $ziel && cp $db* $ziel/; }")) {
        Abbruch 'Die Sicherung ist gescheitert, deshalb wurde nichts aktualisiert.'
    }
}

# TubeVault legt nie von selbst eine neue Datenbank an; bei der ersten Einrichtung erlaubt es die Marke genau einmal
if (-not (Im-Container '[ -f /app/data/db/tubevault.db ]' -Still)) {
    # Lief TubeVault hier schon? Merker dieses Skripts, Merkdatei des Backends, Anmeldedaten oder ein vorhandener Container
    $spuren = @('.eingerichtet', 'datenbank.json', 'cookies.txt') | Where-Object { Test-Path (Join-Path $Klon "config/$_") }
    $lief = $spuren -or (docker ps -a --quiet --filter 'name=^/tubevault-backend$')
    if ($lief -and -not $Neu) {
        Abbruch ("Die Datenbank fehlt. TubeVault war hier schon eingerichtet: Stimmen die Angaben in der .env, und gibt es das " +
            "Docker-Volume noch? Sicherungen liegen unter $(Join-Path $medien 'exports/backups').`n" +
            'Nur wenn wirklich leer neu angefangen werden soll: einrichten.ps1 -Neu')
    }
    if (-not (Im-Container 'mkdir -p /app/data/db && touch /app/data/db/.neu-einrichten')) { Abbruch 'Der Datenbankordner ist nicht beschreibbar.' }
}

if (-not (Docker-Aufruf @('compose', 'up', '-d', '--build'))) { Abbruch 'Der Start ist gescheitert, die Meldung steht darüber.' }
$port = Env-Wert 'TUBEVAULT_FRONTEND_PORT'
if (-not $port) { $port = '8032' }
$ende = (Get-Date).AddSeconds($WartenS)
while (-not (Bereit "http://127.0.0.1:$port")) {
    if ((Get-Date) -gt $ende) { Abbruch "TubeVault antwortet nach $WartenS s nicht. Gründe nennt: docker compose logs tubevault-backend" }
    Start-Sleep -Seconds 2
}
New-Item -ItemType File -Force $Merker | Out-Null
Write-Host ''
Write-Host "TubeVault läuft: http://localhost:$port"
