@echo off
chcp 65001 >nul
title Meshtastic Configurator - Упрощённая сборка .exe

echo ══════════════════════════════════════════════════════════
echo   Meshtastic Configurator v2.7.15 - Сборка .exe (Упрощённая)
echo ══════════════════════════════════════════════════════════
echo.

:: Проверка Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Python не найден! Установите Python 3.10+ и добавьте в PATH.
    pause
    exit /b 1
)

:: Установка зависимостей
echo [1/3] 📦 Установка зависимостей...
pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

:: Очистка
if exist "dist" rmdir /s /q dist
if exist "build" rmdir /s /q build

:: Сборка .exe (одна команда, collect-all делает основную работу)
echo.
echo [2/3] 🔨 Сборка .exe...
pyinstaller --noconfirm --onefile --windowed ^
    --name "MeshtasticConfigurator" ^
    --collect-all customtkinter ^
    --collect-all meshtastic ^
    --hidden-import=serial.tools.list_ports_windows ^
    meshtastic_configurator.py

echo.
if exist "dist\MeshtasticConfigurator.exe" (
    echo ══════════════════════════════════════════════════════════
    echo   ✅ СБОРКА УСПЕШНА!
    echo   📁 Файл: dist\MeshtasticConfigurator.exe
    echo ══════════════════════════════════════════════════════════
) else (
    echo   ❌ ОШИБКА СБОРКИ! Проверьте лог выше.
)

echo.
pause
