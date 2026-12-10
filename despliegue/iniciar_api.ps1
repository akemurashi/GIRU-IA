<#
  Levanta la API GIRU-IA en Windows leyendo las variables de <repo>\.env.

  Uso (desde cualquier carpeta):
      powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1
      powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1 -Check
      powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1 -Python "py -3.12" -SitePackages "C:\ruta\.venv\Lib\site-packages"

  -Python        intérprete a usar. Por defecto <repo>\.venv\Scripts\python.exe.
                 En servidores con Smart App Control que bloquea el python.exe del
                 .venv, usar el Python oficial firmado: -Python "py -3.12" junto con
                 -SitePackages apuntando a las librerías del .venv.
  -SitePackages  carpeta site-packages a agregar a PYTHONPATH (opcional).
  -Check         solo verifica dependencias, no levanta la API.

  Guardar este archivo como UTF-8 CON BOM (PowerShell 5.1 lee como ANSI los .ps1 sin BOM).
#>
param(
    [string]$Python = "",
    [string]$SitePackages = "",
    [switch]$Check
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repo ".env"

if (Test-Path $envFile) {
    foreach ($linea in Get-Content $envFile -Encoding UTF8) {
        $l = $linea.Trim()
        if ($l -eq "" -or $l.StartsWith("#")) { continue }
        $i = $l.IndexOf("=")
        if ($i -lt 1) { continue }
        $nombre = $l.Substring(0, $i).Trim()
        $valor = $l.Substring($i + 1).Trim().Trim('"')
        # .env manda: así cada instancia queda definida por su propio .env, aunque
        # haya variables GIRU_* fijadas a nivel de usuario para otra instalación.
        $previo = [Environment]::GetEnvironmentVariable($nombre)
        if ($previo -and $previo -ne $valor) {
            Write-Warning "$nombre estaba en '$previo'; se usa el de .env: '$valor'"
        }
        [Environment]::SetEnvironmentVariable($nombre, $valor, "Process")
    }
    Write-Host "Variables cargadas desde $envFile"
} else {
    Write-Warning "No existe $envFile (copiar .env.ejemplo a .env). Se usan las variables ya definidas."
}

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
if ($SitePackages) { $env:PYTHONPATH = $SitePackages }

if (-not $Python) { $Python = Join-Path $repo ".venv\Scripts\python.exe" }
$partes = $Python -split " ", 2
$exe = $partes[0]
$extra = @()
if ($partes.Count -gt 1) { $extra = $partes[1] -split " " }

$argumentos = $extra + @((Join-Path $repo "run_api.py"))
if ($Check) { $argumentos += "--check" }

Write-Host "GIRU_PROYECTO = $(if ($env:GIRU_PROYECTO) { $env:GIRU_PROYECTO } else { "$repo\grafo (por defecto)" })"
Write-Host "GIRU_BUSCADOR = $(if ($env:GIRU_BUSCADOR) { $env:GIRU_BUSCADOR } else { "$repo\buscador (por defecto)" })"
Write-Host "Lanzando: $exe $($argumentos -join ' ')"
& $exe @argumentos
exit $LASTEXITCODE
