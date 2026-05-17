@echo off
chcp 65001 >nul
title Meshtastic Configurator - Build .exe

echo ══════════════════════════════════════════════════════════
echo   Meshtastic Configurator v2.7.15 - Сборка .exe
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

:: Очистка предыдущей сборки
echo.
echo [2/3] 🧹 Очистка предыдущей сборки...
if exist "dist" rmdir /s /q dist
if exist "build" rmdir /s /q build
if exist "meshtastic_configurator.spec" del /q meshtastic_configurator.spec

:: Сборка .exe
echo.
echo [3/3] 🔨 Сборка .exe (PyInstaller)...
pyinstaller --noconfirm --onefile --windowed ^
    --name "MeshtasticConfigurator" ^
    --icon "NONE" ^
    --add-data "%LOCALAPPDATA%\Programs\Python\Python310\Lib\site-packages\customtkinter;customtkinter/" ^
    --add-data "%LOCALAPPDATA%\Programs\Python\Python310\Lib\site-packages\meshtastic;meshtastic/" ^
    --hidden-import=customtkinter ^
    --hidden-import=meshtastic ^
    --hidden-import=meshtastic.serial_interface ^
    --hidden-import=meshtastic.tcp_interface ^
    --hidden-import=serial ^
    --hidden-import=serial.tools ^
    --hidden-import=serial.tools.list_ports ^
    --hidden-import=PIL ^
    --hidden-import=PIL._tkinter_finder ^
    --hidden-import=google.protobuf ^
    --hidden-import=pubsub ^
    --hidden-import=dotmap ^
    --hidden-import=pyqrcode ^
    --hidden-import=pypng ^
    --hidden-import=requests ^
    --collect-all customtkinter ^
    --collect-all meshtastic ^
    meshtastic_configurator.py

echo.
if exist "dist\MeshtasticConfigurator.exe" (
    echo ══════════════════════════════════════════════════════════
    echo   ✅ СБОРКА УСПЕШНА!
    echo   📁 Файл: dist\MeshtasticConfigurator.exe
    echo   Размер:
    dir /b "dist\MeshtasticConfigurator.exe" | xargs -I{} du -h "dist/{}" 2>nul || echo     (проверьте в Проводнике)
    echo ══════════════════════════════════════════════════════════
) else (
    echo ══════════════════════════════════════════════════════════
    echo   ❌ ОШИБКА СБОРКИ! Проверьте лог выше.
    echo ══════════════════════════════════════════════════════════
)

echo.
pause
