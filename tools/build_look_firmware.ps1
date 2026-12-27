# Build the classic ESP32 firmware with the LOOK command (see firmware/look/).
# Needs: ESP-SDR at $Sdr with firmware/look/look.patch applied, ESP-IDF at $Idf, tools installed into $Tools.
param(
    [string]$Sdr = '.\\esp-sdr',
    [string]$Idf = '.\\esp-idf',
    [string]$Tools = '.\\tools'
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$out = Join-Path $repo 'firmware\look'
$env:IDF_TOOLS_PATH = $Tools
$env:IDF_COMPONENT_MANAGER = '0'
$ErrorActionPreference = 'Continue'  # export.ps1 and idf.py write progress to stderr
. (Join-Path $Idf 'export.ps1') | Out-Null
idf.py -C $Sdr -B (Join-Path $Sdr 'build-look') -DIDF_TARGET=esp32 "-DSDKCONFIG=$Sdr\build-look\sdkconfig" `
    "-DSDKCONFIG_DEFAULTS=$Sdr\sdkconfig.defaults.esp32;$out\sdkconfig.look" build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Copy-Item (Join-Path $Sdr 'build-look\esp_sdr.bin') (Join-Path $out 'esp_sdr.bin') -Force
Copy-Item (Join-Path $Sdr 'build-look\bootloader\bootloader.bin') (Join-Path $out 'bootloader.bin') -Force
Copy-Item (Join-Path $Sdr 'build-look\partition_table\partition-table.bin') (Join-Path $out 'partition-table.bin') -Force
Get-ChildItem $out\*.bin | Select-Object Name, Length
