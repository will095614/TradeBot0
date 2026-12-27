@echo off
rem Starts TradeBot0 from source.  dev_test.bat [gui ^| self-test ^| cli ^| evolve ^| pytest]
setlocal
pushd "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Python is missing: %~dp0%PY%
    echo Create .venv and install requirements.txt first.
    popd & exit /b 1
)
set "TASK=%~1"
if defined TASK goto :run
echo.
echo   1  Start the app
echo   2  Check that it is complete
echo   3  Backtest of the past month
echo   4  Backtest of 95 days with evolution
echo   5  Run all tests
echo   0  Exit
echo.
choice /c 123450 /n /m "Choose: "
if errorlevel 6 popd & exit /b 0
if errorlevel 5 set "TASK=pytest" & goto :run
if errorlevel 4 set "TASK=evolve" & goto :run
if errorlevel 3 set "TASK=cli" & goto :run
if errorlevel 2 set "TASK=self-test" & goto :run
set "TASK=gui"

:run
if "%~1"=="" (set "WAIT=1") else (set "WAIT=")
if "%TASK%"=="gui" "%PY%" main.py & goto :done
if "%TASK%"=="self-test" "%PY%" main.py --self-test & goto :done
if "%TASK%"=="cli" "%PY%" main.py --cli & goto :done
if "%TASK%"=="evolve" "%PY%" main.py --cli --evolve 3 & goto :done
if "%TASK%"=="pytest" "%PY%" -m pytest -q & goto :done
echo Unknown command: %TASK%. Use gui, self-test, cli, evolve or pytest.
popd & exit /b 2

:done
set "RESULT=%ERRORLEVEL%"
popd
if defined WAIT pause
exit /b %RESULT%
