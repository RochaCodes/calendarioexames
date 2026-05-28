@echo off
REM ======================================================
REM  run_win.bat - Lanca o FinalV3_win.mod no Windows.
REM  O proprio .mod escreve os resultados em Dados.xlsx
REM  (folha "resultado_exames") via SheetConnection.
REM ======================================================
setlocal
cd /d "%~dp0"

if defined OPLRUN if exist "%OPLRUN%" goto :run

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
  echo ERRO: oplrun nao encontrado. Define a variavel de ambiente OPLRUN
  echo       ou poe o oplrun.exe no PATH.
  exit /b 1
)

:run
echo ^>^>^> "%OPLRUN%" FinalV3_win.mod FinalV3.dat
"%OPLRUN%" FinalV3_win.mod FinalV3.dat
if errorlevel 1 (
  echo.
  echo ERRO: oplrun terminou com codigo %errorlevel%.
  exit /b %errorlevel%
)

echo.
echo Concluido. Resultados na folha "resultado_exames" de Dados.xlsx.
endlocal
