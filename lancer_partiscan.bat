@echo off
rem Starts PartiScan. On first launch, creates a local Python environment
rem and installs the dependencies (Internet connection required).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Premiere installation : creation de l'environnement Python...
    py -3 -m venv .venv || python -m venv .venv
    if errorlevel 1 (
        echo Python 3.10 ou plus recent est requis : https://www.python.org/downloads/
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    copy /y requirements.txt ".venv\requirements.installed" >nul
)
rem new version with new dependencies (e.g. OCR): installed only once
fc /b requirements.txt ".venv\requirements.installed" >nul 2>&1
if errorlevel 1 (
    echo Mise a jour des composants de PartiScan...
    rem onnxruntime for the processor and onnxruntime-directml for the graphics card
    rem cannot coexist: the old one is removed before installing the new one
    ".venv\Scripts\python.exe" -m pip show onnxruntime >nul 2>&1 && ".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt && copy /y requirements.txt ".venv\requirements.installed" >nul
    rem failure, no connection for instance: back to the processor version
    ".venv\Scripts\python.exe" -c "import onnxruntime" >nul 2>&1 || ".venv\Scripts\python.exe" -m pip install onnxruntime
)
rem onnxruntime (processor) installed over onnxruntime-directml (graphics card):
rem it hides the graphics card version; removed, and the graphics card version reinstalled
".venv\Scripts\python.exe" -c "import importlib.metadata as m; m.distribution('onnxruntime'); m.distribution('onnxruntime-directml')" >nul 2>&1
if not errorlevel 1 (
    echo Activation de la carte graphique pour les reseaux de PartiScan...
    ".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime
    ".venv\Scripts\python.exe" -m pip install --force-reinstall --no-deps onnxruntime-directml
    ".venv\Scripts\python.exe" -c "import onnxruntime" >nul 2>&1 || ".venv\Scripts\python.exe" -m pip install onnxruntime
)
start "" ".venv\Scripts\pythonw.exe" -m partiscan %*
