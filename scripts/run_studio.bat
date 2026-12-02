@echo off
REM Lanceur principal de VideoAI Studio
setlocal
set STUDIO_ROOT=E:\VideoAI_Studio
if exist "%STUDIO_ROOT%\application\.venv\Scripts\activate.bat" (
    call "%STUDIO_ROOT%\application\.venv\Scripts\activate.bat"
) else (
    echo Premier lancement : environnement virtuel absent, creation...
    py -3 -m venv "%~dp0.application\.venv"
    call "%~dp0.application\.venv\Scripts\activate.bat"
    python -m pip install --upgrade pip -q
    python -m pip install -r "%~dp0requirements.txt" -q
)

set VIDEOAI_HOME=%STUDIO_ROOT%
if exist "%STUDIO_ROOT%\application\videoai_studio" (
    cd /d "%STUDIO_ROOT%\application"
) else (
    cd /d "%~dp0.."
)

echo Demarrage de VideoAI Studio...
python -m videoai_studio.cli gui
if errorlevel 1 (
    echo.
    echo [ERREUR] Le studio ne s'est pas lance. Consultez les logs dans %VIDEOAI_HOME%\logs
    pause
)
endlocal
