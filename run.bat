@echo off
cd /d "%~dp0"
rem Settings of another Python would load the wrong files
set PYTHONHOME=
set PYTHONPATH=
if not exist .venv\Scripts\python.exe (
    echo Setting up FTC Blocks, this happens only once...
    py -3 -m venv .venv || python -m venv .venv || goto :nopython
)
.venv\Scripts\python -c "import sys, importlib.util as u; sys.exit(not all(map(u.find_spec, ('tree_sitter', 'tree_sitter_java', 'webview', 'anthropic', 'winpty'))))" 2>nul || .venv\Scripts\python -m pip install -e . || goto :failed
.venv\Scripts\python -m ftcblocks %*
goto :eof
:nopython
echo Python 3.10 or newer is needed: https://www.python.org/downloads/
pause
goto :eof
:failed
echo Installing failed. Check your internet connection and try again.
pause
