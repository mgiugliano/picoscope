@echo off
setlocal
set ROOT_DIR=%~dp0
set PYTHONPATH=%ROOT_DIR%python;%PYTHONPATH%
python %*
