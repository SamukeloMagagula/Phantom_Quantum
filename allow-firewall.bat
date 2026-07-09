@echo off
REM Open port 8000 in Windows firewall so students on the same Wi-Fi can connect.
REM Must be run as Administrator (right-click -> Run as administrator).

net session >nul 2>nul
if errorlevel 1 (
    echo.
    echo  Right-click this file and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)

netsh advfirewall firewall delete rule name="QuantumBreach v4" >nul 2>nul
netsh advfirewall firewall add rule name="QuantumBreach v4" dir=in action=allow protocol=TCP localport=8000
if errorlevel 1 (
    echo  Firewall rule add failed.
    pause
    exit /b 1
)

echo.
echo  Firewall rule "QuantumBreach v4" added for TCP port 8000.
echo  Students on the same Wi-Fi can now reach the server.
echo.
pause
