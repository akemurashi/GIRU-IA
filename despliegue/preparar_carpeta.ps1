<#
  Arma una instancia NUEVA e INDEPENDIENTE de GIRU-IA en el servidor Windows:
  código, corpus, librerías, índice del buscador y configuración propios, sin
  referencias a las carpetas de otras versiones (dev\GIRU_IA_72b, dev\buscador,
  dev\.venv). La API de esta instancia usa otro puerto (8001 por defecto), así
  que puede convivir con la de producción.

  Uso (desde la carpeta del repo):
      powershell -ExecutionPolicy Bypass -File despliegue\preparar_carpeta.ps1 -Destino C:\Users\investigadores\GIRU_final

  Parámetros:
      -Destino        carpeta nueva (no debe existir o debe estar vacía)
      -Corpus         carpeta input\ a copiar (por defecto dev\GIRU_IA_72b\input)
      -Buscador       lancedb_buscador a copiar (por defecto dev\buscador\lancedb_buscador).
                      Pasar "" para no copiarlo y generarlo después con indexar_chunks.py
      -Puerto         puerto de la API de esta instancia (por defecto 8001)
      -SitePackages   NO instalar librerías y usar estas (p. ej. dev\.venv\Lib\site-packages).
                      Por defecto se instalan en <Destino>\libs para que la instancia no
                      dependa de ningún otro entorno.

  No modifica nada fuera de -Destino: solo lee el repo, el corpus y el buscador.
  Guardar como UTF-8 con BOM (PowerShell 5.1).
#>
param(
    [Parameter(Mandatory = $true)][string]$Destino,
    [string]$Corpus = "C:\Users\investigadores\dev\GIRU_IA_72b\input",
    [string]$Buscador = "C:\Users\investigadores\dev\buscador\lancedb_buscador",
    [int]$Puerto = 8001,
    [string]$SitePackages = ""
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

function Paso($t) { Write-Host "`n=== $t" -ForegroundColor Cyan }
function Robocopiar($desde, $hacia, [string[]]$extra) {
    & robocopy $desde $hacia /E /NFL /NDL /NJH /NJS /NP @extra | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy falló ($LASTEXITCODE): $desde -> $hacia" }
}

# ------------------------------------------------------------------ comprobaciones
if ((Test-Path $Destino) -and (Get-ChildItem $Destino -Force | Select-Object -First 1)) {
    throw "$Destino ya existe y no está vacía. Elegir otra carpeta."
}
if (-not (Test-Path (Join-Path $repo "run_api.py"))) { throw "No encuentro el repo en $repo" }
if (-not (Test-Path $Corpus)) { throw "No existe el corpus: $Corpus" }
$nmd = (Get-ChildItem $Corpus -Recurse -Filter *.md).Count
Write-Host "Repo:    $repo"
Write-Host "Destino: $Destino"
Write-Host "Corpus:  $Corpus ($nmd archivos .md)"

# ------------------------------------------------------------------ 1. código
Paso "1/6 Código del repo"
New-Item -ItemType Directory -Force $Destino | Out-Null
Robocopiar $repo $Destino @("/XD", ".git", "__pycache__", "sesiones_datos", "libs", ".venv",
                            "/XF", ".env", "*.zip", "troceo_revision.csv")
Write-Host "ok"

# ------------------------------------------------------------------ 2. corpus
Paso "2/6 Corpus -> grafo\input (copia; el original no se toca)"
Robocopiar $Corpus (Join-Path $Destino "grafo\input") @()
$ncopiados = (Get-ChildItem (Join-Path $Destino "grafo\input") -Recurse -Filter *.md).Count
if ($ncopiados -ne $nmd) { throw "Se copiaron $ncopiados de $nmd archivos .md" }
Write-Host "ok ($ncopiados .md)"

# ------------------------------------------------------------------ 3. buscador
Paso "3/6 Índice del buscador"
if ($Buscador -and (Test-Path $Buscador)) {
    Robocopiar $Buscador (Join-Path $Destino "buscador\lancedb_buscador") @()
    Write-Host "ok (copiado de $Buscador)"
} else {
    Write-Host "No se copió: generarlo con indexar_chunks.py (docs\INDEXACION.md, paso 7)" -ForegroundColor Yellow
}

# ------------------------------------------------------------------ 4. librerías
Paso "4/6 Librerías de Python"
if ($SitePackages) {
    $libs = $SitePackages
    Write-Host "Se usan las existentes: $libs" -ForegroundColor Yellow
} else {
    $libs = Join-Path $Destino "libs"
    & py -3.12 -m pip install --disable-pip-version-check -q --target $libs -r (Join-Path $Destino "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Falló pip install (ver mensajes arriba)" }
    Write-Host "ok ($libs)"
}

# ------------------------------------------------------------------ 5. configuración
Paso "5/6 .env y grail.yaml"
$clave = [guid]::NewGuid().ToString("N")
$envTxt = Get-Content (Join-Path $Destino ".env.ejemplo") -Encoding UTF8
$envTxt = $envTxt -replace '^GIRU_API_KEY=.*', "GIRU_API_KEY=$clave" `
                  -replace '^#GIRU_PUERTO=.*', "GIRU_PUERTO=$Puerto" `
                  -replace '^#GIRU_PROYECTO=.*', "GIRU_PROYECTO=$Destino\grafo" `
                  -replace '^#GIRU_BUSCADOR=.*', "GIRU_BUSCADOR=$Destino\buscador" `
                  -replace '^#GIRU_SESIONES=.*', "GIRU_SESIONES=$Destino\sesiones_datos"
[IO.File]::WriteAllLines((Join-Path $Destino ".env"), $envTxt, (New-Object Text.UTF8Encoding $false))

# Caché de LLM encendido mientras se indexa (permite cortar y retomar)
$yaml = Join-Path $Destino "grafo\grail.yaml"
$y = [IO.File]::ReadAllText($yaml, [Text.Encoding]::UTF8)
$y = $y -replace 'cache_enabled: false', 'cache_enabled: true '
[IO.File]::WriteAllText($yaml, $y, (New-Object Text.UTF8Encoding $false))
Write-Host "ok (clave de esta instancia en .env; llm.cache_enabled: true para indexar)"

# ------------------------------------------------------------------ 6. entorno.ps1
Paso "6/6 entorno.ps1 (cargar en cada ventana nueva: . .\entorno.ps1)"
$entorno = @"
# Generado por preparar_carpeta.ps1. Uso, en cada ventana nueva de PowerShell:
#     cd $Destino ; . .\entorno.ps1
`$GIRU = "$Destino"
`$env:PYTHONPATH = "$libs"
`$env:PYTHONIOENCODING = "utf-8"; `$env:PYTHONUTF8 = "1"
foreach (`$l in Get-Content "`$GIRU\.env" -Encoding UTF8) {
    `$l = `$l.Trim(); if (`$l -eq "" -or `$l.StartsWith("#")) { continue }
    `$i = `$l.IndexOf("="); if (`$i -lt 1) { continue }
    [Environment]::SetEnvironmentVariable(`$l.Substring(0, `$i).Trim(), `$l.Substring(`$i + 1).Trim(), "Process")
}
function idx { Push-Location "`$GIRU\grafo"; try { py -3.12 "`$GIRU\indexacion\indexar.py" @args } finally { Pop-Location } }
function api { py -3.12 "`$GIRU\run_api.py" @args }
function verificar { py -3.12 "`$GIRU\indexacion\empaquetar_indice.py" --grafo "`$GIRU\grafo" --buscador "`$GIRU\buscador" --solo-verificar }
function empaquetar { py -3.12 "`$GIRU\indexacion\empaquetar_indice.py" --grafo "`$GIRU\grafo" --buscador "`$GIRU\buscador" @args }
function vigencias { py -3.12 "`$GIRU\vigencias\postproceso.py" --grafo "`$GIRU\grafo" @args }
function familias { py -3.12 "`$GIRU\indexacion\familias_versiones.py" --corpus "`$GIRU\grafo\input" @args }
Write-Host "GIRU-IA en `$GIRU  |  puerto `$env:GIRU_PUERTO  |  librerías `$env:PYTHONPATH"
Write-Host "Comandos: idx --revisar . | idx index . | verificar | vigencias | familias | api --check | api | empaquetar --salida <zip>"
"@
[IO.File]::WriteAllText((Join-Path $Destino "entorno.ps1"), $entorno, (New-Object Text.UTF8Encoding $true))
Write-Host "ok"

Write-Host "`nListo. Siguientes pasos (docs\INDEXACION.md):" -ForegroundColor Green
Write-Host "  cd $Destino"
Write-Host "  . .\entorno.ps1"
Write-Host "  api --check          # librerías y API cargan"
Write-Host "  idx --revisar .      # troceo por documento, sin LLM"
