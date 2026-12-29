@echo off
cd /d "%~dp0"
if exist "%USERPROFILE%\miniconda3\envs\Haseeb\python.exe" (
  "%USERPROFILE%\miniconda3\envs\Haseeb\python.exe" run.py
) else if exist "%USERPROFILE%\anaconda3\envs\Haseeb\python.exe" (
  "%USERPROFILE%\anaconda3\envs\Haseeb\python.exe" run.py
) else (
  call conda activate Haseeb
  python run.py
)
pause
