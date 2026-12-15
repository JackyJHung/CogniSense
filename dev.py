#!/usr/bin/env python3
"""One-command developer workflow for CogniSense, on Windows, macOS and Linux.

    python dev.py setup    create backend/.venv, install everything, train the
                           demo models, install the web app's packages
    python dev.py run      start the API (port 8000) and the web app (port 5173)
                           together; Ctrl+C stops both
    python dev.py test     run the backend test suite
    python dev.py train    retrain the demo models on synthetic data
    python dev.py desktop  start the Tkinter desktop client

Plain Python with no dependencies, so it works before anything is installed,
including on Windows where `make` is usually missing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
WEB = ROOT / "web_app"
VENV = BACKEND / ".venv"
VENV_PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _env() -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(BACKEND), env.get("PYTHONPATH", "")])
    return env


def _run(cmd: list[str], cwd: Path) -> None:
    print(f"\n$ {' '.join(cmd)}   (in {cwd.relative_to(ROOT) or '.'})")
    subprocess.run(cmd, cwd=cwd, env=_env(), check=True)


def _npm() -> str:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm not found. Install Node.js LTS from https://nodejs.org, then run this again.")
    return npm


def _need_venv() -> None:
    if not VENV_PY.exists():
        sys.exit("No backend/.venv yet. Run `python dev.py setup` first.")


def _checkpoints_present() -> bool:
    ckpts = BACKEND / "app" / "ml" / "checkpoints"
    return (ckpts / "behavioral_mlp.pt").exists() and (ckpts / "speech_cnn.pt").exists()


def setup() -> None:
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11+ is needed; this is {sys.version.split()[0]}.")
    if not VENV_PY.exists():
        print("Creating backend/.venv ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    _run([str(VENV_PY), "-m", "pip", "install", "--upgrade", "pip"], BACKEND)
    _run([str(VENV_PY), "-m", "pip", "install", "-r", "requirements.txt", "-r", "requirements-dev.txt"], BACKEND)
    train()
    _run([_npm(), "ci"], WEB)
    print("\nSetup done. Start everything with:  python dev.py run")


def train() -> None:
    _need_venv()
    _run([str(VENV_PY), "-m", "app.ml.train_models"], BACKEND)


def test() -> None:
    _need_venv()
    env = _env()
    env.setdefault("COGNISENSE_DISABLE_SCHEDULER", "1")
    subprocess.run([str(VENV_PY), "-m", "pytest", "tests", "-q"], cwd=BACKEND, env=env, check=True)


def run() -> None:
    _need_venv()
    if not _checkpoints_present():
        print("No trained models found; training the demo models first.")
        train()
    if not (WEB / "node_modules").exists():
        _run([_npm(), "ci"], WEB)
    procs = [
        subprocess.Popen(
            [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
            cwd=BACKEND, env=_env(),
        ),
        subprocess.Popen([_npm(), "run", "dev"], cwd=WEB, env=_env()),
    ]
    print("\nAPI:      http://127.0.0.1:8000/docs")
    print("Web app:  http://localhost:5173")
    print("Ctrl+C stops both.\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


def desktop() -> None:
    _need_venv()
    subprocess.run([str(VENV_PY), "main.py"], cwd=ROOT / "desktop_app", env=_env(), check=True)


COMMANDS = {"setup": setup, "run": run, "test": test, "train": train, "desktop": desktop}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    try:
        COMMANDS[sys.argv[1]]()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
