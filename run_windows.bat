@echo off
cd /d "%~dp0"
py -3.12 -m pip install "kivy==2.3.1" av numpy pillow requests pypdf || goto fail
py -3.12 main.py && exit /b
echo Retrying with a graphics mode for older GPUs...
set KIVY_GL_BACKEND=angle_sdl2
py -3.12 main.py && exit /b
:fail
echo Something went wrong. Copy the text above to get help.
pause
