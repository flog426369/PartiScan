<#
Builds the PartiScan MSIX package (Windows 10 1809 and later, x64).

Steps: executable (PyInstaller, with a check of the embedded components), images,
manifest, package (MakeAppx from the Windows SDK), then, optionally, test signing.

Examples (from the PartiScan folder):
  packaging\windows\construire_msix.bat                 unsigned package (to upload to the Microsoft Store)
  packaging\windows\construire_msix.bat -Test           package signed with a test certificate (installation on this PC)
  packaging\windows\construire_msix.bat -Test -InstallerCertificat   (+ trusts the certificate; administrator rights)

For the Microsoft Store, -Name and -Publisher must match EXACTLY the values
"Package/Identity/Name" and "Package/Identity/Publisher" of the Partner Center account.
#>
param(
    [string]$Name = "PartiScan",
    [string]$Publisher = "CN=PartiScan",
    [string]$PublisherDisplayName = "Flog426369",
    [switch]$Test,
    [switch]$InstallerCertificat,
    [switch]$SansExe   # reuses the executable already built
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Here = $PSScriptRoot
$Build = Join-Path $Root "build_msix"
$Py = Join-Path $Root ".venv\Scripts\python.exe"
Set-Location $Root

function Etape($t) { Write-Host ""; Write-Host "=== $t" -ForegroundColor Cyan }

if (-not (Test-Path $Py)) { throw "Environnement Python introuvable : $Py (lancer d'abord lancer_partiscan.bat)" }
New-Item -ItemType Directory -Force -Path $Build | Out-Null

# ------------------------------------------------------------------ 1. executable
$Version = & $Py (Join-Path $Here "make_version_info.py") $Root (Join-Path $Build "version_info.txt") $PublisherDisplayName
if ($LASTEXITCODE -ne 0) { throw "Lecture de la version impossible" }
$Version = $Version.Trim()
Write-Host "PartiScan $Version"
if (-not $SansExe) {
    Etape "Exécutable (PyInstaller) et contrôle des composants embarqués"
    # (PowerShell 5.1: the messages that pip and PyInstaller write to stderr would stop the script)
    $ErrorActionPreference = "Continue"
    & $Py -m pip show pyinstaller *> $null
    if ($LASTEXITCODE -ne 0) { & $Py -m pip install pyinstaller; if ($LASTEXITCODE -ne 0) { throw "Installation de PyInstaller impossible" } }
    # audio playback: the SoundFont (36 MB, not in Git) downloaded once into partiscan\sound
    & $Py (Join-Path $Root "tools\get_soundfont.py")
    if ($LASTEXITCODE -ne 0) { Write-Warning "Banque de sons non téléchargée : la lecture utilisera le synthétiseur MIDI du système" }
    & $Py -m PyInstaller (Join-Path $Here "PartiScan.spec") --noconfirm --distpath (Join-Path $Build "dist") --workpath (Join-Path $Build "work")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller a échoué (voir les messages ci-dessus)" }
    $ErrorActionPreference = "Stop"
}
$Exe = Join-Path $Build "dist\PartiScan\PartiScan.exe"
if (-not (Test-Path $Exe)) { throw "Exécutable absent : $Exe" }

# ------------------------------------------------------------------ 2. package content
Etape "Contenu du paquet"
$Pkg = Join-Path $Build "paquet"
if (Test-Path $Pkg) { Remove-Item -Recurse -Force $Pkg }
New-Item -ItemType Directory -Force -Path $Pkg | Out-Null
Copy-Item -Recurse (Join-Path $Build "dist\PartiScan") (Join-Path $Pkg "PartiScan")
Copy-Item (Join-Path $Root "LICENSE") (Join-Path $Pkg "LICENSE.txt")
$Lic = Join-Path $Pkg "PartiScan\_internal\licences"
if (Test-Path $Lic) { Copy-Item -Recurse $Lic (Join-Path $Pkg "licences") }
& $Py (Join-Path $Here "make_assets.py") (Join-Path $Root "partiscan\gui\icon.png") (Join-Path $Pkg "Assets")
if ($LASTEXITCODE -ne 0) { throw "Images du paquet impossibles" }

$xml = Get-Content -Raw -Encoding UTF8 (Join-Path $Here "AppxManifest.xml.in")
$esc = { param($s) [System.Security.SecurityElement]::Escape($s) }
$xml = $xml.Replace("@NAME@", (& $esc $Name)).Replace("@PUBLISHER@", (& $esc $Publisher))
$xml = $xml.Replace("@PUBLISHER_DISPLAY@", (& $esc $PublisherDisplayName)).Replace("@VERSION@", $Version)
[System.IO.File]::WriteAllText((Join-Path $Pkg "AppxManifest.xml"), $xml, (New-Object System.Text.UTF8Encoding $false))

# ------------------------------------------------------------------ 3. Windows SDK tools
function Trouver($exe) {
    $bases = @("${env:ProgramFiles(x86)}\Windows Kits\10\bin", "$env:ProgramFiles\Windows Kits\10\bin")
    foreach ($b in $bases) {
        if (Test-Path $b) {
            $c = Get-ChildItem -Path $b -Recurse -Filter $exe -ErrorAction SilentlyContinue |
                 Where-Object { $_.FullName -match "\\x64\\" } | Sort-Object FullName | Select-Object -Last 1
            if ($c) { return $c.FullName }
        }
    }
    return $null
}
$MakeAppx = Trouver "makeappx.exe"
if (-not $MakeAppx) {
    throw ("MakeAppx.exe introuvable : installer le SDK Windows, par exemple`n" +
           "  winget install --id Microsoft.WindowsSDK.10.0.26100`n" +
           "puis relancer avec -SansExe (l'exécutable est déjà prêt).")
}

# ------------------------------------------------------------------ 4. MSIX package
Etape "Paquet MSIX"
$Out = Join-Path $Build "PartiScan-$Version-x64.msix"
& $MakeAppx pack /o /d $Pkg /p $Out
if ($LASTEXITCODE -ne 0) { throw "MakeAppx a échoué" }

# ------------------------------------------------------------------ 5. test signing (optional)
if ($Test) {
    Etape "Signature de test"
    $SignTool = Trouver "signtool.exe"
    if (-not $SignTool) { throw "signtool.exe introuvable (SDK Windows)" }
    $cert = Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -eq $Publisher -and $_.FriendlyName -eq "PartiScan test" } |
            Select-Object -First 1
    if (-not $cert) {
        $cert = New-SelfSignedCertificate -Type Custom -Subject $Publisher -KeyUsage DigitalSignature `
            -FriendlyName "PartiScan test" -CertStoreLocation "Cert:\CurrentUser\My" `
            -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
    }
    $Pfx = Join-Path $Build "PartiScan-test.pfx"
    $Cer = Join-Path $Build "PartiScan-test.cer"
    $pass = ConvertTo-SecureString -String "partiscan" -Force -AsPlainText
    Export-PfxCertificate -Cert $cert -FilePath $Pfx -Password $pass | Out-Null
    Export-Certificate -Cert $cert -FilePath $Cer | Out-Null
    & $SignTool sign /fd SHA256 /f $Pfx /p partiscan $Out
    if ($LASTEXITCODE -ne 0) { throw "Signature impossible" }
    if ($InstallerCertificat) {
        # the test certificate must be trusted to install the package (once per PC)
        Import-Certificate -FilePath $Cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
        Write-Host "Certificat de test approuvé (Personnes autorisées)."
    } else {
        Write-Host "Avant la 1re installation : approuver $Cer (double-clic > Installer le certificat >"
        Write-Host "Ordinateur local > Personnes autorisées), ou relancer avec -InstallerCertificat (administrateur)."
    }
}

Etape "Terminé"
Write-Host "Paquet : $Out"
if (-not $Test) { Write-Host "Paquet non signé : à déposer tel quel sur le Microsoft Store (qui le signe)." }
