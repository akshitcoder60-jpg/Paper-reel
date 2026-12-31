"""Run on Windows: python build_exe.py  ->  dist/PaperReel.exe"""
import os
import PyInstaller.__main__
from kivy_deps import glew, sdl2

args = ["main.py", "--name=PaperReel", "--onefile", "--windowed",
        "--collect-all=av", "--collect-all=kivy",
        "--icon=assets/icon.ico",
        f"--add-data=fonts{os.pathsep}fonts", f"--add-data=assets{os.pathsep}assets"]
for folder in sdl2.dep_bins + glew.dep_bins:
    args.append(f"--add-binary={os.path.join(folder, '*.dll')}{os.pathsep}.")
PyInstaller.__main__.run(args)
