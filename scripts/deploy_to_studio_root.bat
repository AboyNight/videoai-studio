@echo off
REM Copy the app + launcher into the install root (E:\VideoAI_Studio)
setlocal
set STUDIO_ROOT=E:\VideoAI_Studio
echo Copie vers %STUDIO_ROOT%...
if not exist "%STUDIO_ROOT%" mkdir "%STUDIO_ROOT%"
xcopy /E /I /Y "%~dp0..\videoai_studio" "%STUDIO_ROOT%\application\videoai_studio" >nul
xcopy /E /I /Y "%~dp0..\docs" "%STUDIO_ROOT%\documentation" >nul
copy /Y "%~dp0run_studio.bat" "%STUDIO_ROOT%\Lancer_VideoAI_Studio.bat" >nul
echo Termine. Lancez "%STUDIO_ROOT%\Lancer_VideoAI_Studio.bat"
pause
