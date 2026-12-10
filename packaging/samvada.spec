# What: PyInstaller recipe that turns the samvada core into a self-contained folder (onedir) with a `samvada` program.
# Why:  users should install the core like any other program, without Python. The core source stays untouched.
# How:  collect the core, Reticulum and LXMF with their data files (RNS loads its interface modules by globbing .py
#       files, so the .py files are shipped too), the package metadata (plugins are also found through entry points),
#       and the whole Python standard library, because plugins are free-form code that may import any of it.
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

# Standard-library parts that need a GUI or are only for developing Python; everything else is included for plugins.
SKIP = {"tkinter", "turtle", "turtledemo", "idlelib", "test", "lib2to3", "ensurepip", "venv", "pydoc_data"}
stdlib = sorted(m for m in sys.stdlib_module_names if m not in SKIP and not m.startswith("_") and "." not in m)

datas, hidden = [], list(stdlib)
for pkg in ("samvada", "RNS", "LXMF"):
    datas += collect_data_files(pkg, include_py_files=True)
    hidden += collect_submodules(pkg)
for dist in ("samvada", "rns", "lxmf", "aiohttp"):
    datas += copy_metadata(dist)

a = Analysis(["entry.py"], datas=datas, hiddenimports=hidden, excludes=["tkinter"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="samvada", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="samvada")
