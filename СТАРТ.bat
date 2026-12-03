@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"
title Бот заявок на трансфер

rem --- слишком длинный путь ломает браузер Facebook: переносим в C:\transfers
set "P=%~dp0"
if not "!P:~50,1!"=="" if /i not "!P!"=="C:\transfers\" (
  echo Папка лежит в слишком длинном пути, копирую в C:\transfers ...
  robocopy "%~dp0." "C:\transfers" /E /XD .venv __pycache__ >nul
  start "" "C:\transfers\СТАРТ.bat"
  exit /b 0
)

rem --- 1. установка всего нужного (только пока не завершена)
if not exist ".venv\.installed" (
  call :find_python
  if not defined PY (
    echo Python не найден - устанавливаю автоматически ^(несколько минут^)...
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
    call :find_python
  )
  if not defined PY (
    echo Не удалось установить Python автоматически.
    echo Скачайте его с https://www.python.org/downloads/ ^(галочка "Add python.exe to PATH"^) и запустите СТАРТ.bat снова.
    pause
    exit /b 1
  )
  echo Ставлю нужные файлы, это займёт несколько минут...
  if not exist ".venv\Scripts\python.exe" ( !PY! -m venv .venv || (echo Не удалось создать .venv & pause & exit /b 1) )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Ошибка установки. Проверьте интернет и запустите СТАРТ.bat снова. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m playwright install chromium || echo Браузер для Facebook не установился - Facebook работать не будет.
  echo ok> ".venv\.installed"
)

rem --- 2. настройки и входы (спросит только то, чего не хватает)
if not exist config.yaml copy config.example.yaml config.yaml >nul
".venv\Scripts\python.exe" -m app.first_run || (echo. & echo Настройка не завершена. Запустите СТАРТ.bat ещё раз. & pause & exit /b 1)

rem --- 3. работа; при падении перезапускается сам
:loop
".venv\Scripts\python.exe" -m app
echo Бот остановился, перезапуск через 10 секунд... (закройте окно, чтобы выключить)
timeout /t 10 >nul
goto loop

:find_python
set "PY="
for %%C in ("py -3" "python") do if not defined PY (
  %%~C --version >nul 2>nul && set "PY=%%~C"
)
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
exit /b 0
