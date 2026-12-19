"""Build one portable Windows x64 ZIP from a built app and verified upstream files."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.request import Request, build_opener
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard import URL as PANEL_URL, VERSION as PANEL_VERSION, SHA256 as PANEL_SHA, ReleaseRedirect

CORE_VERSION = "v1.19.35"
CORE_URL = f"https://github.com/MetaCubeX/mihomo/releases/download/{CORE_VERSION}/mihomo-windows-amd64-v1-{CORE_VERSION}.zip"
CORE_SHA = "41c6bb95874d4975a4438e7afbebbb148cfc3167bf81d421a7243ceb9a338962"
SOURCE_URL = f"https://codeload.github.com/MetaCubeX/mihomo/tar.gz/refs/tags/{CORE_VERSION}"
SOURCE_SHA = "e12ba99db5c0d551c32d1701e86e06827942c2e87e675570cdcffacc08fa5647"
LICENSE_URL = f"https://raw.githubusercontent.com/MetaCubeX/metacubexd/{PANEL_VERSION}/LICENSE"
LICENSE_SHA = "cd0735ba06f26a0008bbca399890c7ca87fe129aacc302c2e33fb03e60a4e8c3"
ASSETS = {
    "core.zip": (CORE_URL, CORE_SHA, 32 * 1024 * 1024),
    "mihomo-source.tar.gz": (SOURCE_URL, SOURCE_SHA, 8 * 1024 * 1024),
    "metacubexd.tgz": (PANEL_URL, PANEL_SHA, 8 * 1024 * 1024),
    "MetaCubeXD-LICENSE.txt": (LICENSE_URL, LICENSE_SHA, 128 * 1024),
}
TOP = "MihomoWinLite-v0.1.1-win-x64"

def asset(name, directory, cache):
    url, expected, size_limit = ASSETS[name]
    output = directory / name
    with (
        (cache / name).open("rb") if cache else
        build_opener(ReleaseRedirect()).open(Request(url, headers={"User-Agent": "MihomoWinLite"}), timeout=55)
    ) as response:
        size = 0
        sha = hashlib.sha256()
        with output.open("wb") as out:
            while data := response.read(1024 * 1024):
                size += len(data)
                if size > size_limit:
                    raise ValueError(f"Upstream asset too large: {name}")
                sha.update(data)
                out.write(data)
    if sha.hexdigest() != expected:
        raise ValueError(f"Upstream SHA-256 mismatch: {name}")
    return output

def copy_core(source, target):
    with ZipFile(source) as z:
        member = z.getinfo("mihomo-windows-amd64-v1.exe")
        if member.is_dir() or not 1 <= member.file_size <= 80 * 1024 * 1024:
            raise ValueError("Unexpected upstream Windows core executable")
        with z.open(member) as payload, target.open("wb") as out:
            shutil.copyfileobj(payload, out)

def make(app, output, cache=None):
    output.parent.mkdir(parents=True, exist_ok=True)
    if not app.is_file():
        raise FileNotFoundError(app)
    with tempfile.TemporaryDirectory(prefix="mihomo-dist-") as tmp:
        temp = Path(tmp)
        stage = temp / TOP
        stage.mkdir()
        notices = stage / "third-party"
        notices.mkdir()
        all_assets = {name: asset(name, temp, cache) for name in ASSETS}
        copy_core(all_assets["core.zip"], stage / "mihomo.exe")
        shutil.copy2(app, stage / "MihomoWinLite.exe")
        shutil.copy2(all_assets["metacubexd.tgz"], stage / "metacubexd.tgz")
        shutil.copy2(all_assets["mihomo-source.tar.gz"], notices / "Mihomo-v1.19.35-source.tar.gz")
        shutil.copy2(all_assets["MetaCubeXD-LICENSE.txt"], notices / "MetaCubeXD-LICENSE.txt")
        shutil.copy2(ROOT / "README.md", stage / "README.md")
        shutil.copy2(ROOT / "examples" / "tun.yaml", stage / "config.tun.example.yaml")
        # Use Windows line endings independently of the build workstation.
        bat = (ROOT / "start-core.bat").read_text(encoding="ascii")
        (stage / "start-core.bat").write_bytes(bat.replace("\n", "\r\n").encode("ascii"))
        shutil.copy2(ROOT / "examples" / "direct.yaml", stage / "直连测试.yaml")
        (notices / "UPSTREAM.md").write_text(
            f"# Upstream components\n\n"
            f"- Mihomo {CORE_VERSION} (GPL-3.0), exact upstream Windows x64 binary, renamed to `mihomo.exe`.\n"
            f"  - Binary: {CORE_URL}\n"
            f"  - Tagged source with GPL license and upstream build workflows: {SOURCE_URL}\n"
            f"  - The same tagged source archive is enclosed in this directory; see its LICENSE and .github/workflows/build.yml.\n"
            f"- MetaCubeXD {PANEL_VERSION} (MIT), unchanged static release archive.\n"
            f"  - Binary/static archive: {PANEL_URL}\n"
            f"  - Source: https://github.com/MetaCubeX/metacubexd/tree/{PANEL_VERSION}\n"
            f"  - The MIT copyright and license notice is enclosed in this directory.\n",
            encoding="utf-8",
        )
        partial = output.with_suffix(".tmp")
        with ZipFile(partial, "w", ZIP_DEFLATED, compresslevel=6) as z:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(temp).as_posix())
        with ZipFile(partial) as z:
            if z.testzip():
                raise ValueError("ZIP CRC check failed")
        partial.replace(output)
    print(f"Built {output.name} ({output.stat().st_size:,} bytes)")

if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--app", type=Path, default=ROOT / "dist" / "MihomoWinLite.exe")
    args.add_argument("--out", type=Path, default=ROOT / "dist" / (TOP + ".zip"))
    args.add_argument("--asset-cache", type=Path, help="Directory containing the exact verified upstream asset files")
    p = args.parse_args()
    make(p.app, p.out, p.asset_cache)
