@echo off
rem Windows: duplo clique para abrir a interface do calendario de exames.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo A preparar o Python pela primeira vez, so acontece uma vez...
  py -3 -m venv .venv || python -m venv .venv
  .venv\Scripts\pip install -q -r requirements.txt
)
.venv\Scripts\python.exe interface.py
pause
