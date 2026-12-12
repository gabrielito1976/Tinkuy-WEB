@echo off
setlocal
rem ======================================================================
rem  Tinkuy Web v1.0 - lanzador para Windows
rem  Archivo ASCII con CRLF, sin tildes. Exige Python 3.9+ de 64 bits.
rem ======================================================================
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"
title Tinkuy Web v1.0

set "PYCMD="
set "VPY=%~dp0.venv\Scripts\python.exe"

rem --- 1) Si ya existe .venv, verificar que sea de 64 bits y 3.9+
if exist "%VPY%" (
  "%VPY%" "%~dp0collector.py" --verificar-python >nul 2>nul
  if errorlevel 1 (
    echo El entorno .venv fue creado con un Python de 32 bits o inservible. Se recreara.
    rmdir /s /q "%~dp0.venv"
  )
)
if exist "%VPY%" goto instalar

rem --- 2) Buscar Python 3.9+ de 64 bits
:buscar
call :probar_py -3.12-64
if not defined PYCMD call :probar_py -3.13-64
if not defined PYCMD call :probar_py -3-64
if not defined PYCMD call :probar_exe python
if not defined PYCMD call :probar_exe python3
if not defined PYCMD call :probar_exe "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PYCMD call :probar_exe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYCMD call :probar_exe "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYCMD call :probar_exe "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
if not defined PYCMD call :probar_exe "%LOCALAPPDATA%\Programs\Python\Python39\python.exe"
if defined PYCMD goto crear_venv

echo.
echo No se encontro Python 3.9 o superior de 64 bits.
echo (Con Python de 32 bits Playwright no funciona: no se puede compilar greenlet.)
echo.
set "R="
set /p "R=Instalar Python 3.12 de 64 bits con winget ahora? (S/N): "
if /i "%R%"=="S" goto winget
echo Se abrira la pagina oficial de descarga. Instale Python 3.12 "Windows installer (64-bit)".
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:winget
winget install -e --id Python.Python.3.12 --architecture x64 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
  echo No se pudo instalar con winget. Se abrira la pagina oficial de descarga.
  start "" "https://www.python.org/downloads/windows/"
  pause
  exit /b 1
)
echo Python instalado. Buscando nuevamente...
goto buscar

:crear_venv
echo Usando Python: %PYCMD%
%PYCMD% -m venv "%~dp0.venv"
if errorlevel 1 (
  echo No se pudo crear el entorno virtual.
  pause
  exit /b 1
)

rem --- 3) Instalar dependencias solo la primera vez
:instalar
if exist "%~dp0.venv\listo.txt" goto menu
echo.
echo Primera ejecucion: instalando dependencias (requiere internet)...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto error_instalar
"%VPY%" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto error_instalar
"%VPY%" -m playwright install chromium
if errorlevel 1 goto error_instalar
echo listo> "%~dp0.venv\listo.txt"
goto menu

:error_instalar
echo.
echo FALLO la instalacion de dependencias. Revise la conexion a internet y vuelva a ejecutar.
pause
exit /b 1

rem --- 4) Menu
:menu
cls
echo ============================================================
echo   TINKUY WEB v1.0 - Captura web pericial
echo ============================================================
echo.
echo   1. Iniciar sesion manualmente (Chromium visible, sin grabar)
echo   2. Captura asistida (Chromium visible: usted navega y se captura la pagina actual)
echo   3. Adquirir URL o lista de URLs (pide URL, expediente, operador, cargo y lugar)
echo   4. Eliminar datos de sesion guardados en Chromium (perfil dedicado)
echo   5. Abrir la carpeta de evidencias
echo   6. Salir
echo.
choice /c 123456 /n /m "Elija una opcion (1-6): "
if errorlevel 6 goto salir
if errorlevel 5 goto abrir
if errorlevel 4 goto limpiar
if errorlevel 3 goto adquirir
if errorlevel 2 goto asistida
if errorlevel 1 goto sesion
goto menu

:sesion
"%VPY%" "%~dp0collector.py" sesion
echo.
pause
goto menu

:asistida
"%VPY%" "%~dp0collector.py" asistida
echo.
pause
goto menu

:adquirir
"%VPY%" "%~dp0collector.py" adquirir
echo.
pause
goto menu

:limpiar
"%VPY%" "%~dp0collector.py" limpiar
echo.
pause
goto menu

:abrir
if not exist "%~dp0evidencias" mkdir "%~dp0evidencias"
start "" "%~dp0evidencias"
goto menu

:salir
endlocal
exit /b 0

rem ---------------------------------------------------------------------
rem Subrutinas: prueban un Python candidato (3.9+ y 64 bits)
rem ---------------------------------------------------------------------
:probar_py
if defined PYCMD goto :eof
py %1 "%~dp0collector.py" --verificar-python >nul 2>nul
if errorlevel 1 goto :eof
set "PYCMD=py %1"
goto :eof

:probar_exe
if defined PYCMD goto :eof
"%~1" "%~dp0collector.py" --verificar-python >nul 2>nul
if errorlevel 1 goto :eof
set PYCMD="%~1"
goto :eof
