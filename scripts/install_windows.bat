@echo off
REM ============================================================
REM  VideoAI Studio - Installation sur Windows 11 (une seule fois)
REM  Ce script : cree le dossier E:\VideoAI_Studio, verifie Python,
REM  installe les dependances et prepare FFmpeg.
REM ============================================================
setlocal enabledelayedexpansion

set STUDIO_ROOT=E:\VideoAI_Studio
set /p STUDIO_ROOT=Dossier d'installation [%STUDIO_ROOT%] :

echo.
echo === 1/5 Dossier d'installation : %STUDIO_ROOT%
if not exist "%STUDIO_ROOT%" mkdir "%STUDIO_ROOT%"

echo === 2/5 Verification de Python
where py >nul 2>nul
if errorlevel 1 (
    echo [ERREUR] Python n'est pas installe ou pas dans le PATH.
    echo Installez Python 3.11 ou 3.13 depuis https://www.python.org/downloads/
    echo (cochez "Add python.exe to PATH" pendant l'installation^)
    pause & exit /b 1
)
py -3 --version

echo === 3/5 Creation de l'environnement virtuel
py -3 -m venv "%STUDIO_ROOT%\application\.venv"
call "%STUDIO_ROOT%\application\.venv\Scripts\activate.bat"
python -m pip install --upgrade pip -q

echo === 4/5 Installation des dependances (plusieurs minutes)
python -m pip install -r "%~dp0..\requirements.txt" -q
if errorlevel 1 (
    echo [ERREUR] Echec d'installation. Verifiez votre connexion internet puis relancez.
    pause & exit /b 1
)

echo === 5/5 Verification de FFmpeg
where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo FFmpeg systeme absent : les binaires de secours seront telecharges
    echo automatiquement au premier lancement (paquet static-ffmpeg^).
)

echo.
echo Copie de l'application vers %STUDIO_ROOT%\application
xcopy /E /I /Y "%~dp0..\videoai_studio" "%STUDIO_ROOT%\application\videoai_studio" >nul
xcopy /Y "%~dp0..\requirements.txt" "%STUDIO_ROOT%\application\" >nul

echo.
echo === Installation terminee ===
echo Lancez le studio avec : %STUDIO_ROOT%\Lancer_VideoAI_Studio.bat
echo (ou executez scripts\install_shortcut.ps1 pour creer un raccourci sur le bureau^)
pause
