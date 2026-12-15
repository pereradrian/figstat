"""Build the installable package for the system this runs on (PyInstaller cannot cross-build).

    python -m venv build/venv
    build/venv/Scripts/python -m pip install pyinstaller .   (macOS: build/venv/bin/python)
    build/venv/Scripts/python packaging/build.py

Result: dist/FigStat-windows.zip, or .tar.gz on macOS and Linux. Not code-signed or notarised.
"""
import importlib.metadata as metadata
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def licences(folder):
    """The package contains other people's libraries: their licence texts travel with it."""
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(folder, "LICENSE.txt"))
    target = os.path.join(folder, "third-party-licences")
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        for f in dist.files or []:
            if f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")) and os.path.isfile(dist.locate_file(f)):
                os.makedirs(os.path.join(target, name), exist_ok=True)
                flat = "_".join(part for part in f.parts if part not in ("..", "."))[-100:]
                shutil.copy(dist.locate_file(f), os.path.join(target, name, flat))
    for candidate in (os.path.join(sys.base_prefix, "LICENSE.txt"), os.path.join(sys.base_prefix, "LICENSE_PYTHON.txt"), os.path.join(os.path.dirname(os.__file__), "LICENSE.txt")):
        if os.path.isfile(candidate):
            os.makedirs(os.path.join(target, "Python"), exist_ok=True)
            shutil.copy(candidate, os.path.join(target, "Python", "LICENSE.txt"))
            break


def main():
    if os.path.isdir(os.path.join(sys.base_prefix, "conda-meta")):
        sys.exit("build with Python from python.org, not conda: a conda build lacks system libraries and does not start")
    dist = os.path.join(ROOT, "dist")
    work = os.path.join(ROOT, "build", "pyinstaller")
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "FigStat",
            "--distpath", dist, "--workpath", work, "--specpath", work, "--paths", ROOT,
            "--exclude-module", "tkinter", "--exclude-module", "pytest"]
    for backend in ("agg", "pdf", "ps", "svg"):  # chosen by name at export time, so the analyser cannot see them
        args += ["--hidden-import", "matplotlib.backends.backend_" + backend]
    for item in ("static",):
        source = os.path.join(ROOT, "figstat", item)
        target = "figstat" if os.path.isfile(source) else "figstat/" + item
        args += ["--add-data", f"{source}{os.pathsep}{target}"]
    subprocess.run(args + [os.path.join(ROOT, "packaging", "launcher.py")], check=True, cwd=ROOT)
    licences(os.path.join(dist, "FigStat"))
    kind = "zip" if SYSTEM == "windows" else "gztar"  # tar keeps the execute permission and links
    archive = shutil.make_archive(os.path.join(dist, f"FigStat-{SYSTEM}"), kind, dist, "FigStat")
    print(f"built {archive} ({os.path.getsize(archive) // 1048576} MB)")


if __name__ == "__main__":
    main()
