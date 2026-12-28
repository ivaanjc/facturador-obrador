@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Facturacion Obrador Belis

where py >nul 2>nul
if %errorlevel%==0 (
    set "PYTHON=py -3"
) else (
    set "PYTHON=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo Preparando la aplicacion por primera vez...
    echo Esto puede tardar unos minutos y necesita conexion a internet.
    %PYTHON% -m venv .venv
    if errorlevel 1 (
        echo.
        echo [ERROR] No se pudo crear el entorno. Comprueba que Python esta instalado.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERROR] No se pudieron instalar las dependencias.
        pause
        exit /b 1
    )
)

start "" ".venv\Scripts\pythonw.exe" facturador2026.py
