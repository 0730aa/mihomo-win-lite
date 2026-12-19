"""Install the pinned official MetaCubeXD static dashboard."""
import hashlib
import io
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

VERSION = "v1.280.2"
URL = f"https://github.com/MetaCubeX/metacubexd/releases/download/{VERSION}/compressed-dist.tgz"
SHA256 = "feeae9a2fbd9fe63cb7ce9aafc009e4ddfc2fb51fedbb552848d827c4caec565"
MAX_DOWNLOAD = 8 * 1024 * 1024
MAX_EXPANDED = 32 * 1024 * 1024

class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if (u.scheme != "https" or u.hostname not in
                {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise RuntimeError("面板下载跳转到了非预期站点。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch_dashboard():
    req = Request(URL, headers={"User-Agent": "MihomoWinLite"})
    with build_opener(ReleaseRedirect()).open(req, timeout=25) as response:
        return response.read(MAX_DOWNLOAD + 1)

def install_dashboard(home, blob):
    if len(blob) > MAX_DOWNLOAD or hashlib.sha256(blob).hexdigest() != SHA256:
        raise RuntimeError("面板下载未通过 SHA-256 校验，未安装。")
    home = Path(home)
    target = home / "dashboard"
    if (target / "index.html").is_file():
        return
    with tempfile.TemporaryDirectory(prefix="dashboard-", dir=home) as stage_dir:
        stage = Path(stage_dir) / "payload"
        stage.mkdir()
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
            total = 0
            for count, entry in enumerate(archive, 1):
                relative = PurePosixPath(entry.name)
                total += entry.size
                if (count > 4096 or total > MAX_EXPANDED or relative.is_absolute() or
                        ".." in relative.parts or "\\" in entry.name or ":" in entry.name or
                        not (entry.isdir() or entry.isfile())):
                    raise RuntimeError("面板压缩包含不受支持的条目，未安装。")
                dest = stage.joinpath(*relative.parts)
                if entry.isdir():
                    dest.mkdir(parents=True, exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(entry) as source, dest.open("xb") as out:
                        shutil.copyfileobj(source, out)
        if not (stage / "index.html").is_file():
            raise RuntimeError("面板包缺少首页，未安装。")
        if target.exists():
            raise RuntimeError("本地面板目录已存在但不完整。请先在数据目录中移走 dashboard。")
        stage.rename(target)
