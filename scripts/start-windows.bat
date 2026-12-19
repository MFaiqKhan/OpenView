@echo off
rem Start OpenView on this Windows desktop with a cloud model.
rem   scripts\start-windows.bat            speak: "OpenView, open Edge"
rem   scripts\start-windows.bat --typed    type the tasks in this window instead
rem The first run installs what is missing into a folder called .venv next to this one, and asks for the key.
rem Programs that are open now stay hidden from the model. Close OpenView with the X on its panel, or Ctrl+C here.
setlocal
cd /d "%~dp0.."
set PY=.venv\Scripts\python.exe
set TYPED=
if exist %PY% goto installed
py -3 -m venv .venv || python -m venv .venv || goto nopython
%PY% -m pip install --upgrade pip
%PY% -m pip install -e ".[voice,phone,live]" && goto installed
echo The speech part did not install. Trying without it.
%PY% -m pip install -e ".[phone]" || pip install -e . || goto failed
set TYPED=--typed --no-voice
:installed
if exist "%APPDATA%\Tandem\deepseek-key" goto start
if not "%TANDEM_API_KEY%%DEEPSEEK_API_KEY%"=="" goto start
echo.
echo OpenView needs the key of a cloud model once. It is stored only for you, on this computer.
echo For a key from DeepSeek itself just press Enter twice.
set URL=
set MODEL=
set /p URL=Address of the service, for example https://api.example.com/v1: 
set /p MODEL=Name of the model there: 
if "%URL%"=="" (%PY% -m tandem.cli key) else (%PY% -m tandem.cli key --api-url "%URL%" --api-model "%MODEL%")
if errorlevel 1 goto end
:start
%PY% -m tandem.cli start --mode drive --model deepseek --hide-open-windows %TYPED% %*
goto end
:nopython
echo Python 3.12 or newer is missing. Get it from https://www.python.org/downloads/windows/ and start this again.
goto end
:failed
rmdir /s /q .venv
echo The installation did not work. The lines above say why.
:end
endlocal
pause
