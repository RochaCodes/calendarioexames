@echo off
REM ======================================================
REM  run_win.bat - Lanca o FinalV3_win.mod no Windows.
REM  1) corre oplrun (gera resultado.csv)
REM  2) converte resultado.csv -> Dados.xlsx (resultado_exames)
REM     via python + openpyxl
REM ======================================================
setlocal
cd /d "%~dp0"

REM --- Localizar oplrun ------------------------------------------------
if defined OPLRUN if exist "%OPLRUN%" goto :have_oplrun

for %%P in (
  "C:\Program Files\IBM\ILOG\CPLEX_Studio2211\opl\bin\x64_win64\oplrun.exe"
  "C:\Program Files\IBM\ILOG\CPLEX_Studio221\opl\bin\x64_win64\oplrun.exe"
  "C:\Program Files\IBM\ILOG\CPLEX_Studio201\opl\bin\x64_win64\oplrun.exe"
) do if exist %%P set "OPLRUN=%%~P"

if not defined OPLRUN (
  where oplrun.exe >nul 2>nul
  if %errorlevel% equ 0 set "OPLRUN=oplrun.exe"
)

if not defined OPLRUN (
  echo ERRO: oplrun nao encontrado. Define OPLRUN ou poe oplrun.exe no PATH.
  exit /b 1
)

:have_oplrun

REM --- Localizar python ------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo ERRO: python nao encontrado. Instala de https://www.python.org/downloads/
  exit /b 1
)

REM --- Excel -> .dat ---------------------------------------------------
%PY% xlsx_to_dat.py
if errorlevel 1 exit /b 1

REM --- Correr CPLEX ----------------------------------------------------
if exist resultado.csv del /q resultado.csv
echo ^>^>^> "%OPLRUN%" FinalV3_win.mod _gerado.dat
"%OPLRUN%" FinalV3_win.mod _gerado.dat
if errorlevel 1 (
  echo.
  echo ERRO: oplrun terminou com codigo %errorlevel%.
  exit /b %errorlevel%
)

REM --- CSV -> Excel ----------------------------------------------------
%PY% csv_to_xlsx.py
if errorlevel 1 exit /b 1

echo.
echo Concluido.
endlocal
