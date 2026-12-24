@echo off
rem Add your own item to a pack, preview its fit on the character, build outfits and export wiki or client media (local output, prints a per-slot table).
rem args: add|preview|build|body|composite|export ... (see tools\whole-outfit\run.py --help)
call "%~dp0..\_shared\common.bat" || exit /b 1
call "%~dp0..\_shared\need-python.bat" || exit /b 1
"%SPRITEMOTION_PYTHON%" tools\whole-outfit\run.py %*
