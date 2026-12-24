@echo off
rem Run the Fit Lab and Wardrobe browser-code tests (node --test in tools\fit-lab\web and tools\wardrobe\web) and print the result.
call "%~dp0..\_shared\common.bat" || exit /b 1
where node >nul 2>&1 || (echo [SpriteMotion] Node.js is not installed: needed for the Fit Lab web tests.& exit /b 1)
set "SM_RC=0"
for %%D in (tools\fit-lab\web tools\wardrobe\web) do (
  pushd %%D || exit /b 1
  node --test || set "SM_RC=1"
  popd
)
exit /b %SM_RC%
