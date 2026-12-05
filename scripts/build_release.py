"""Build the portable Windows release from a dedicated, locked build environment."""

import hashlib
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from version import VERSION


def build_notices(notices):
    notices.mkdir()
    runtime = (ROOT / "backend/runtime-windows.txt").read_text(encoding="utf-8").splitlines()
    for name in [line.split("==")[0] for line in runtime] + ["PyInstaller"]:
        package = distribution(name)
        licenses = [
            file for file in package.files
            if re.match(r"(LICENSE|NOTICE|COPYING)", file.name, re.IGNORECASE)
        ]
        if not licenses:
            raise RuntimeError(f"No license files found for {name}")
        directory = notices / f"{name}-{package.version}"
        for file in licenses:
            relative = Path(*file.parts[1:])
            target = directory / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(package.locate_file(file), target)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notices / "CPython.txt")
    shutil.copyfile(ROOT / "frontend/dist/.vite/license.md", notices / "Frontend.md")
    modules = ROOT / "frontend/node_modules"
    shutil.copyfile(modules / "@fullcalendar/core/LICENSE.md", notices / "FullCalendar Core.md")
    shutil.copyfile(modules / "temporal-spec/LICENSE", notices / "Temporal Spec.txt")


def main():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize < 2**32:
        raise SystemExit("Build this release on Windows x64.")
    if sys.version_info[:3] != (3, 15, 2):
        raise SystemExit("Build this release with Python 3.15.2 x64.")
    for filename in ("backend/runtime-windows.txt", "scripts/requirements-release.txt"):
        for line in (ROOT / filename).read_text(encoding="utf-8").splitlines():
            if "==" not in line:
                continue
            name, expected = line.split("==")
            if distribution(name).version != expected:
                raise SystemExit(f"Install the locked release requirements before building ({name}).")

    frontend = ROOT / "frontend"
    env = {**os.environ, "VITE_API_URL": "/api"}
    npm = shutil.which("npm.cmd")
    if npm is None:
        raise SystemExit("Install Node.js and npm on the build machine.")
    subprocess.run([npm, "run", "build"], cwd=frontend, env=env, check=True)
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    release = f"Tempora-{VERSION}-windows-x64"
    with TemporaryDirectory(prefix="release-", dir=output) as directory:
        work = Path(directory)
        major, minor, stage, revision = re.fullmatch(r"(\d+)\.(\d+)-(alpha|beta)\.(\d+)", VERSION).groups()
        numeric_version = (int(major), int(minor), 0 if stage == "alpha" else 1, int(revision))
        version_file = work / "version.txt"
        version_file.write_text(
            f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={numeric_version}, prodvers={numeric_version},
                      mask=0x3f, flags=0x2, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable('040904b0', [
            StringStruct('FileDescription', 'Tempora local calendar'),
            StringStruct('FileVersion', '{VERSION}'),
            StringStruct('ProductName', 'Tempora'),
            StringStruct('ProductVersion', '{VERSION}'),
            StringStruct('OriginalFilename', 'Tempora.exe'),
        ])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])
    ]
)""", encoding="utf-8",
        )
        subprocess.run(
            [
                sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx",
                "--name", "Tempora", "--icon", str(frontend / "public/app-icon.ico"),
                "--version-file", str(version_file),
                "--specpath", str(work), "--workpath", str(work / "build"), "--distpath", str(work / "dist"),
                "--add-data", f"{ROOT / 'backend/schema.sql'}:.",
                "--add-data", f"{frontend / 'dist/index.html'}:frontend",
                "--add-data", f"{frontend / 'dist/assets'}:frontend/assets",
                "--add-data", f"{frontend / 'dist/app-icon.ico'}:frontend",
                "--collect-data", "tzdata", "--exclude-module", "pytest", "--exclude-module", "tkinter",
                "--exclude-module", "setuptools", "--exclude-module", "pkg_resources",
                str(ROOT / "backend/launch.py"),
            ],
            env={**env, "PYINSTALLER_CONFIG_DIR": str(work / "cache")},
            cwd=ROOT, check=True,
        )
        bundle = work / "dist/Tempora"
        build_notices(bundle / "Third-party notices")
        shutil.copyfile(ROOT / "README.md", bundle / "README.md")
        (bundle / "release.json").write_text(json.dumps({
            "version": VERSION,
            "platform": "windows-x64",
            "python": platform.python_version(),
            "packager": distribution("PyInstaller").version,
            "signed": False,
        }, indent=2) + "\n", encoding="utf-8")
        archive = work / f"{release}.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=6) as result:
            for file in sorted(bundle.rglob("*")):
                if file.is_file():
                    result.write(file, Path(release) / file.relative_to(bundle))
        with archive.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()
        checksum_file = work / f"{archive.name}.sha256"
        checksum_file.write_text(f"{checksum}  {archive.name}\n", encoding="ascii")
        archive.replace(output / archive.name)
        checksum_file.replace(output / checksum_file.name)
    print(output / f"{release}.zip")


if __name__ == "__main__":
    main()
