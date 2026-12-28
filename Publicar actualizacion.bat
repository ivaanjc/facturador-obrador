@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Publicar actualizacion - Facturacion Obrador Belis

rem ============================================================
rem  Publica una nueva version para que la aplicacion se
rem  actualice sola al pulsar "Buscar actualizacion":
rem    1. Pone el numero de version en el codigo.
rem    2. Compila dist\facturador2026.exe.
rem    3. Crea la release en GitHub con el .exe.
rem    4. Actualiza version.json (con el SHA-256 del .exe)
rem       y lo sube a GitHub. A partir de ahi, las aplicaciones
rem       instaladas veran la actualizacion.
rem  Requisitos: esta carpeta debe ser el clon del repositorio
rem  ivaanjc/facturador-obrador, con git y GitHub CLI (gh)
rem  instalados y con sesion iniciada (gh auth login).
rem ============================================================

set /p VERSION="Nueva version (ej. 2.0.1): "
if "%VERSION%"=="" (
    echo [ERROR] La version no puede estar vacia.
    pause
    exit /b 1
)
set /p MSG="Mensaje de cambios (Enter para omitir): "
if "%MSG%"=="" set MSG=Actualizacion a version %VERSION%

echo.
echo [1/5] Poniendo la version %VERSION% en el codigo...
powershell -NoProfile -Command "(Get-Content facturador2026.py -Raw) -replace 'VERSION_ACTUAL = \"[^\"]+\"', 'VERSION_ACTUAL = \"%VERSION%\"' | Set-Content facturador2026.py -Encoding UTF8"
if errorlevel 1 goto error

echo.
echo [2/5] Compilando el ejecutable...
call "Compilar EXE.bat" /sinpausa
if errorlevel 1 goto error
if not exist "dist\facturador2026.exe" (
    echo [ERROR] No se encontro dist\facturador2026.exe
    goto error
)

echo.
echo [3/5] Calculando la firma SHA-256 del ejecutable...
for /f %%H in ('powershell -NoProfile -Command "(Get-FileHash dist\facturador2026.exe -Algorithm SHA256).Hash.ToLower()"') do set SHA256=%%H
echo SHA-256: %SHA256%

echo.
echo [4/5] Creando la release v%VERSION% en GitHub con el .exe...
gh release create v%VERSION% dist\facturador2026.exe --title "Version %VERSION%" --notes "%MSG%"
if errorlevel 1 goto error

echo.
echo [5/5] Actualizando version.json y subiendo el codigo...
powershell -NoProfile -Command "@{version='%VERSION%'; url='https://github.com/ivaanjc/facturador-obrador/releases/download/v%VERSION%/facturador2026.exe'; sha256='%SHA256%'} | ConvertTo-Json | Set-Content version.json -Encoding UTF8"
git add facturador2026.py version.json README.md LEEME.txt requirements.txt .gitignore "Abrir aplicacion.bat" "Compilar EXE.bat" "Publicar actualizacion.bat" logo.png logo_marca.png icono.ico icono.png flecha.png
git commit -m "%MSG% - v%VERSION%"
git push origin main
if errorlevel 1 goto error

echo.
echo ======================================================
echo  ACTUALIZACION v%VERSION% PUBLICADA
echo  En la aplicacion, al pulsar "Buscar actualizacion",
echo  se descargara e instalara sola y se reiniciara.
echo ======================================================
pause
exit /b 0

:error
echo.
echo [ERROR] Algo ha fallado. Revisa el mensaje anterior.
echo Si la release ya se creo, no la repitas: sube solo
echo version.json y el codigo con git add/commit/push.
pause
exit /b 1
