@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Compilar Facturacion Obrador Belis
set "SINPAUSA=%~1"

where py >nul 2>nul
if %errorlevel%==0 (
    set "PYTHON=py -3"
) else (
    set "PYTHON=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo Preparando el entorno de compilacion...
    echo Esto puede tardar unos minutos y necesita conexion a internet.
    %PYTHON% -m venv .venv
    if errorlevel 1 goto error_entorno
)

echo Instalando dependencias...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto error_dependencias

echo.
echo Compilando facturador2026.exe ...
rem Icono y recursos segun lo que haya en la carpeta: en el zip estan
rem todos, pero en un clon de GitHub no hay logo_marca.png, icono.ico,
rem icono.png ni flecha.png (solo logo.png y fuentes-letra\icono.ico).
rem La app cae sola a logo.png y a fuentes-letra\icono.ico, y la
rem flecha de los desplegables la dibuja la app si falta flecha.png.
set "ICONO_ARG="
if exist "icono.ico" set "ICONO_ARG=--icon icono.ico"
if not exist "icono.ico" if exist "fuentes-letra\icono.ico" set "ICONO_ARG=--icon fuentes-letra\icono.ico"
set DATOS=--add-data "logo.png;."
if exist "logo_marca.png" set DATOS=%DATOS% --add-data "logo_marca.png;."
if exist "icono.ico" set DATOS=%DATOS% --add-data "icono.ico;."
if not exist "icono.ico" if exist "fuentes-letra\icono.ico" set DATOS=%DATOS% --add-data "fuentes-letra\icono.ico;fuentes-letra"
if exist "flecha.png" set DATOS=%DATOS% --add-data "flecha.png;."
".venv\Scripts\pyinstaller.exe" --noconsole --onefile --clean ^
    --name facturador2026 ^
    %ICONO_ARG% ^
    %DATOS% ^
    facturador2026.py
if errorlevel 1 goto error_compilacion

if exist "clientes.json" if not exist "dist\clientes.json" copy "clientes.json" "dist\clientes.json" >nul
if exist "productos.json" if not exist "dist\productos.json" copy "productos.json" "dist\productos.json" >nul

echo.
echo ======================================================
echo  LISTO: dist\facturador2026.exe
echo.
echo  IMPORTANTE antes de usarlo en la tienda:
echo  copia junto al .exe tus clientes.json, productos.json
echo  y config.json actuales, para conservar tus datos y
echo  el numero de factura por el que vas.
echo ======================================================
if "%SINPAUSA%"=="/sinpausa" exit /b 0
pause
exit /b 0

:error_entorno
echo [ERROR] No se pudo crear el entorno. Comprueba que Python esta instalado.
goto fin_error
:error_dependencias
echo [ERROR] No se pudieron instalar las dependencias.
goto fin_error
:error_compilacion
echo [ERROR] Fallo la compilacion.
goto fin_error
:fin_error
if "%SINPAUSA%"=="/sinpausa" exit /b 1
pause
exit /b 1
