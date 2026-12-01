"""Explicit build of pinned MIT DSP dependencies; inference never downloads code."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import tarfile
import urllib.request

REVISIONS = {
    "signalsmith-stretch": "88061fd4eda56a2353c5d65c74aa3f4ccf76f9da",
    "linear": "7bb1c8f36794d6980080ce817c91f8da8fe56a66",
}
DSP_REVISION = "signalsmith-1.3.2-v1"


def source_fingerprint():
    return hashlib.sha256(Path(__file__).with_name("dsp.cpp").read_bytes()).hexdigest()


def build(root: Path):
    directory = root / "dsp"
    directory.mkdir(parents=True, exist_ok=True)
    for name, revision in REVISIONS.items():
        destination = directory / f"{name}-{revision}"
        if not destination.is_dir():
            archive = directory / f"{name}.tar.gz"
            urllib.request.urlretrieve(f"https://codeload.github.com/Signalsmith-Audio/{name}/tar.gz/{revision}", archive)
            with tarfile.open(archive) as bundle:
                bundle.extractall(directory, filter="data")
            archive.unlink()
    compiler = os.environ.get("CXX") or shutil.which("clang++") or shutil.which("g++")
    if not compiler:
        raise ValueError("Install a C++ compiler to build the native DSP adapter.")
    source = Path(__file__).with_name("dsp.cpp")
    output = directory / "voice-dsp.so"
    temporary = directory / "voice-dsp.tmp.so"
    subprocess.run([compiler, *shlex.split(os.environ.get("CXXFLAGS", "")), "-std=c++17", "-O3", "-shared", "-fPIC", str(source), "-o", str(temporary),
                    "-I", str(directory / f"signalsmith-stretch-{REVISIONS['signalsmith-stretch']}"),
                    "-I", str(directory / f"linear-{REVISIONS['linear']}" / "include")], check=True)
    temporary.replace(output)
    (directory / "build.json").write_text(json.dumps({"revision": DSP_REVISION, "sources": REVISIONS,
        "adapterSha256": source_fingerprint(), "binarySha256": hashlib.sha256(output.read_bytes()).hexdigest()}))
    print("Pinned native DSP adapter built.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("storage/voice-lab-worker"))
    build(parser.parse_args().root.resolve())
