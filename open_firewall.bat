@echo off
chcp 65001 >nul
title Открытие порта 8080 в Брандмауэре Windows для Dual Agent Studio
echo =====================================================================
echo  Разрешение входящих подключений на порт 8080 для удаленного доступа
echo =====================================================================
echo.
netsh advfirewall firewall delete rule name="DualAgentStudio8080" >nul 2>&1
netsh advfirewall firewall add rule name="DualAgentStudio8080" dir=in action=allow protocol=TCP localport=8080 profile=any

if %errorlevel% equ 0 (
    echo.
    echo [УСПЕХ] Порт 8080 успешно открыт в Брандмауэре Windows для всех сетей!
    echo Теперь ваш телефон сможет подключиться по локальному адресу в сети Wi-Fi.
) else (
    echo.
    echo [ОШИБКА] Требуются права администратора!
    echo Запустите этот файл правой кнопкой мыши: "Запуск от имени администратора".
)
echo.
pause
