@echo off
REM P298: cai dat MOT LAN de chay app tren may nha (thay Cloud Run).
REM Mo CMD, vao thu muc bingo18 roi go:   scripts\cai_dat_may.bat
REM Mo CMD bang "Run as administrator" thi file nay mo luon cong 8080 cho dien thoai.
setlocal
cd /d "%~dp0\.."
call "%~dp0chon_python.bat"
echo Dung Python: %PY%
%PY% --version
echo.
echo === 1/6 Cai thu vien (requirements.txt + waitress + tzdata) ===
%PY% -m pip install -r requirements-may.txt
if errorlevel 1 (
  echo LOI cai thu vien - xem thong bao o tren.
  pause
  exit /b 1
)
echo.
echo === 2/6 Kiem tra cai dat + chay thu 1 vong du doan ===
set TZ=UTC0
set PYTHONUTF8=1
%PY% chay_may.py --kiem-tra
if errorlevel 1 (
  echo KIEM TRA CHUA DAT - sua theo thong bao o tren roi chay lai file nay.
  pause
  exit /b 1
)
echo.
echo === 3/6 Tu chay app moi khi dang nhap Windows ===
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
schtasks /Create /TN Bingo18App /SC ONLOGON /F /TR "\"%CD%\scripts\chay_app_may.bat\"" >nul 2>&1
if errorlevel 1 goto startup
if exist "%STARTUP%\Bingo18App.bat" del "%STARTUP%\Bingo18App.bat"
echo Da dang ky tac vu Bingo18App.
goto tuong_lua
:startup
> "%STARTUP%\Bingo18App.bat" echo @start "Bingo18 App" "%CD%\scripts\chay_app_may.bat"
echo Khong co quyen Administrator - da dat Bingo18App.bat vao thu muc Startup cua Windows.
:tuong_lua
echo.
echo === 4/6 Mo cong 8080 cho dien thoai cung Wi-Fi ===
netsh advfirewall firewall delete rule name="Bingo18 App 8080" >nul 2>&1
netsh advfirewall firewall add rule name="Bingo18 App 8080" dir=in action=allow protocol=TCP localport=8080 profile=private >nul 2>&1
if errorlevel 1 (
  echo Khong co quyen Administrator - lan dau chay app, Windows hoi thi bam "Allow access".
) else (
  echo Da mo cong 8080.
)
echo.
echo === 5/6 Giam sat watcher (tu bat lai neu chet / treo, bao Telegram) ===
schtasks /Create /TN Bingo18GiamSat /SC MINUTE /MO 5 /F /TR "\"%CD%\scripts\giam_sat_watcher.bat\"" >nul 2>&1
if errorlevel 1 goto giam_sat_startup
if exist "%STARTUP%\Bingo18GiamSat.bat" del "%STARTUP%\Bingo18GiamSat.bat"
echo Da dang ky tac vu Bingo18GiamSat (5 phut/lan).
goto giam_sat_xong
:giam_sat_startup
> "%STARTUP%\Bingo18GiamSat.bat" echo @start "Bingo18 Giam sat" /min "%CD%\scripts\giam_sat_vong.bat"
echo Khong tao duoc tac vu - da dat Bingo18GiamSat.bat vao thu muc Startup (chay tu lan dang nhap sau).
:giam_sat_xong
echo.
echo === 6/6 Chay app ngay ===
start "Bingo18 App" "%CD%\scripts\chay_app_may.bat"
echo XONG. Cua so "Bingo18 App" vua mo ra - de nguyen, KHONG dong.
pause
