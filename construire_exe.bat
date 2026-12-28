@echo off
rem Builds a standalone executable (dist\PartiScan folder) with PyInstaller.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call lancer_partiscan.bat
".venv\Scripts\python.exe" -m pip install pyinstaller
rem audio playback: SoundFont (36 MB) downloaded once into partiscan\sound
".venv\Scripts\python.exe" tools\get_soundfont.py
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name PartiScan --icon icon.ico ^
  --collect-all verovio ^
  --collect-all pymupdf ^
  --collect-all rapidocr ^
  --add-data "partiscan\omr\symbols_model.npz;partiscan\omr" ^
  --add-data "partiscan\omr\expressions_model.npz;partiscan\omr" ^
  --add-data "partiscan\omr\restore_model.onnx;partiscan\omr" ^
  --add-data "partiscan\omr\symbols_net.onnx;partiscan\omr" ^
  --add-data "partiscan\gui\icon*.png;partiscan\gui" ^
  --add-data "partiscan\manual;partiscan\manual" ^
  --add-data "partiscan\sound;partiscan\sound" ^
  --add-data "partiscan\native\win_amd64;partiscan\native\win_amd64" ^
  --hidden-import PySide6.QtMultimedia ^
  --collect-binaries onnxruntime ^
  --hidden-import PySide6.QtSvg ^
  run_partiscan.py
echo.
echo Executable : dist\PartiScan\PartiScan.exe
pause
