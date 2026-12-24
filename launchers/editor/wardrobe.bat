@echo off
rem Open the Wardrobe (browse local 3D client models, dress the animated character, save outfits, export sprites) on http://127.0.0.1:8776 and keep it running here until Ctrl+C.
rem args: [--folder <Models folder>] [--port <port>] [--no-browser]
call "%~dp0..\_shared\common.bat" || exit /b 1
call "%~dp0..\_shared\need-python.bat" || exit /b 1
"%SPRITEMOTION_PYTHON%" tools\wardrobe\run.py %*
exit /b %errorlevel%
