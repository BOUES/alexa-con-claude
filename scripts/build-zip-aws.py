"""Arma dist/asistente-chat-aws.zip para una funcion AWS Lambda propia (Python 3.14, x86_64).

Incluye el codigo y sus dependencias para Linux en la raiz del zip. Nunca incluye la clave:
en AWS la clave va en la variable de entorno ANTHROPIC_API_KEY.
"""
import pathlib
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = DIST / "aws-build"
ZIP = DIST / "asistente-chat-aws.zip"

shutil.rmtree(BUILD, ignore_errors=True)
BUILD.mkdir(parents=True)
subprocess.run([
    sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--no-compile",
    "--target", str(BUILD), "--python-version", "3.14", "--implementation", "cp",
    "--platform", "manylinux2014_x86_64", "--platform", "manylinux_2_28_x86_64",
    "--only-binary=:all:", "-r", str(ROOT / "lambda" / "requirements.txt"),
], check=True)
shutil.rmtree(BUILD / "bin", ignore_errors=True)
shutil.copy(ROOT / "lambda" / "lambda_function.py", BUILD)

with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(BUILD.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            info = zipfile.ZipInfo(f.relative_to(BUILD).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o755 << 16 if ".so" in f.name else 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
shutil.rmtree(BUILD)
print("Creado", ZIP, "%.1f MB" % (ZIP.stat().st_size / 1e6))
