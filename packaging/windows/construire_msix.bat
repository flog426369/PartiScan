@echo off
rem Builds the PartiScan MSIX package (see LISEZMOI_MSIX.txt).
rem   construire_msix.bat            unsigned package (Microsoft Store)
rem   construire_msix.bat -Test      package signed with a test certificate (local installation)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0construire_msix.ps1" %*
pause
