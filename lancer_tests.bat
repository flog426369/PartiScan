@echo off
rem Lance les tests automatiques de PartiScan (sans fenetre, sans toucher a vos donnees).
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "import pytest" >nul 2>&1 || ".venv\Scripts\python.exe" -m pip install "pytest>=7"
set QT_QPA_PLATFORM=offscreen
".venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider tests
echo.
pause
