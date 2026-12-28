@echo off
rem First run installs the libraries (outside OneDrive); later runs start at once.
cd /d "%~dp0"
set "VENV=%USERPROFILE%\.venvs\care-transition"
if not exist "%VENV%\ready.txt" (
  echo Installing libraries, first run only...
  python -m venv "%VENV%" || goto :error
  "%VENV%\Scripts\python" -m pip install -r requirements.txt || goto :error
  echo ok> "%VENV%\ready.txt"
)
"%VENV%\Scripts\python" -m streamlit run app.py
exit /b
:error
echo Setup failed. Check that Python 3.12 or newer is installed.
pause
