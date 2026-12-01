"""Manage the optional local voice engine on loopback port 6422."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

from .native import capabilities

PORT = 6422


def live(root):
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/capabilities",
            headers={"Authorization": "Bearer " + (root / "token").read_text().strip()})
        with urllib.request.urlopen(request, timeout=1) as response:
            data = json.load(response)
            return data if data.get("protocolVersion") == 1 and data.get("engine") == "qwen-mlx" else None
    except (OSError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "prepare", "start", "serve", "stop", "doctor"])
    parser.add_argument("--root", type=Path, default=Path("storage/voice-lab-worker"))
    parser.add_argument("--models-root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    models_root = (args.models_root or root).resolve()
    if args.command == "init":
        root.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(root / "token", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as handle:
                handle.write(secrets.token_urlsafe(48))
        print("Voice engine initialized. Configure the API token file; the token is never printed.")
    elif args.command == "prepare":
        from .catalog import prepare
        prepare(models_root, "qwen-mlx")
        print("Pinned voice model prepared for offline inference.")
    elif args.command == "doctor":
        print(json.dumps({**capabilities(models_root), "workerReachable": live(root) is not None,
                          "tokenPresent": (root / "token").is_file()}, indent=2))
    elif args.command == "serve":
        import uvicorn
        from .worker import create_app
        uvicorn.run(create_app(root, models_root), host="127.0.0.1", port=PORT, access_log=False)
    elif args.command == "start":
        if live(root) is not None:
            print("Voice engine is already running.")
            return
        if not (root / "token").is_file():
            parser.error("Run init first.")
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=1):
                parser.error("Voice engine port is already in use by another service.")
        except OSError:
            pass
        with (root / "worker.log").open("a") as log:
            process = subprocess.Popen([sys.executable, "-m", "voice_lab.worker_cli", "serve",
                "--root", str(root), "--models-root", str(models_root)], stdout=log, stderr=log, start_new_session=True)
        for _ in range(50):
            if live(root):
                print("Voice engine ready on 127.0.0.1:6422.")
                return
            if process.poll() is not None:
                parser.error("Voice engine failed to start; check its private worker.log.")
            time.sleep(.1)
        parser.error("Startup is not yet confirmed; check doctor before retrying.")
    elif args.command == "stop":
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/shutdown", method="POST",
                headers={"Authorization": "Bearer " + (root / "token").read_text().strip()})
            with urllib.request.urlopen(request, timeout=5):
                pass
        except OSError:
            parser.error("Could not confirm shutdown; check doctor and the configured token.")
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", PORT), timeout=.2):
                    pass
            except ConnectionRefusedError:
                print("Voice engine stopped.")
                return
            except OSError:
                pass
            time.sleep(.1)
        parser.error("Shutdown requested; the port has not closed yet.")


if __name__ == "__main__":
    main()
