"""Read-only lookup into the central reference library, plus the shared helpers the tools use.

Standard library only, so any consumer can import it with a plain python3:

    import sys; sys.path.insert(0, "<library root>/scripts")
    import reflib
    lib = reflib.Library()                  # root: $VIDEO_RESEARCH_ROOT, else this file's repository
    ref = lib.get("facebook-1132947506003279")   # or any submitted / canonical URL
    lib.asset_path(ref, "video")            # absolute Path; raises MediaMissing with a fix-it message if absent

Paths in the catalog are POSIX paths relative to the library root, so the same catalog works on Windows and WSL.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT_ENV = "VIDEO_RESEARCH_ROOT"
LEGACY_ROOT_ENV = "PLOTMARGINS_REFERENCES_ROOT"
DEFAULT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_REL = "catalog/references.json"
SCHEMA_VERSION = 1
UNKNOWN = "unknown"


class LibraryError(Exception):
    """Base error; the message always says what to do next."""


class LibraryMissing(LibraryError):
    pass


class ReferenceNotFound(LibraryError):
    pass


class MediaMissing(LibraryError):
    pass


def resolve_root(root=None):
    root = Path(root or os.environ.get(ROOT_ENV) or os.environ.get(LEGACY_ROOT_ENV) or DEFAULT_ROOT).expanduser().resolve()
    if not (root / CATALOG_REL).is_file():
        raise LibraryMissing(
            f"No reference library catalog at {root / CATALOG_REL}. Specify the library "
            f"root, or set {ROOT_ENV} to its path.")
    return root


# ---------- URLs and identities ----------

PLATFORM_HOSTS = {
    "facebook.com": "facebook", "fb.watch": "facebook",
    "instagram.com": "instagram",
    "tiktok.com": "tiktok",
    "youtube.com": "youtube", "youtu.be": "youtube",
}

ID_PATTERNS = {
    "facebook": [r"/reel/(\d+)", r"/videos/(?:[^/]+/)?(\d+)", r"[?&]v=(\d+)"],
    "youtube": [r"[?&]v=([\w-]{11})", r"/shorts/([\w-]{11})", r"youtu\.be/([\w-]{11})", r"/live/([\w-]{11})"],
    "tiktok": [r"/video/(\d+)"],
    "instagram": [r"/(?:reels?|p)/([\w-]+)"],
}


def platform_of(url):
    host = urlsplit(url).netloc.lower()
    for suffix, name in PLATFORM_HOSTS.items():
        if host == suffix or host.endswith("." + suffix):
            return name
    return UNKNOWN


def platform_id_from_url(url):
    """Platform video ID when the URL itself carries one (share links do not). Returns (platform, id or None)."""
    platform = platform_of(url)
    for pat in ID_PATTERNS.get(platform, []):
        m = re.search(pat, url)
        if m:
            return platform, m.group(1)
    return platform, None


def url_key(url):
    """Comparison key for aliases: host without www./m., case-preserving path without trailing slash,
    and only the query parameters that identify a video. Share codes are case-sensitive, so paths keep case."""
    parts = urlsplit(url.strip())
    host = re.sub(r"^(www\.|m\.|mobile\.)", "", parts.netloc.lower())
    path = parts.path.rstrip("/")
    keep = {k: v for k, v in parse_qs(parts.query).items() if k in ("v",)}
    query = "&".join(f"{k}={v[0]}" for k, v in sorted(keep.items()))
    return host + path + ("?" + query if query else "")


def ref_id(platform, platform_id):
    return f"{platform}-{platform_id}"


# ---------- files ----------

def sha256_file(path, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(bufsize), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def copy_verified(src, dest, expected_sha256):
    """Copy to a temp file beside dest, check the hash, then rename into place. Returns dest sha256."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}")
    try:
        shutil.copyfile(src, tmp)
        got = sha256_file(tmp)
        if got != expected_sha256:
            raise LibraryError(f"hash mismatch copying {src} -> {dest}: {got} != {expected_sha256}")
        os.replace(tmp, dest)
        return got
    finally:
        if tmp.exists():
            tmp.unlink()


def read_transcript(path):
    """Adapt nested faster-whisper word records in memory, leaving source bytes intact."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (isinstance(data.get("words"), int) or "words" not in data) and isinstance(data.get("segments"), list):
        words = [{"text": word["word"], "start": word["start"], "end": word["end"]}
                 for segment in data["segments"] for word in segment["words"]]
        if len(words) != data.get("words",len(words)):
            raise ValueError(f"Inconsistent word count in {path}")
        return {"language": data.get("language", "unknown"), "words": words,
                "text": data.get("transcript") or " ".join(w["text"] for w in words)}
    return data


def submitted_urls(root):
    for name, heading in (("INBOX.md", "## Intake"), ("LIBRARY.md", "## Processed")):
        path = root / name
        if path.exists():
            for line in path.read_text(encoding="utf-8").split(heading, 1)[-1].splitlines():
                if line.lstrip().startswith(("https://", "http://")):
                    yield line.split()[0]


class Lock:
    """Cross-platform exclusive lock (O_EXCL lock file) for writers. Readers never need it: writes are atomic."""

    def __init__(self, root, name="library", timeout=600, stale_after=6 * 3600):
        self.path = Path(root) / ".locks" / f"{name}.lock"
        self.timeout, self.stale_after = timeout, stale_after

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.time() + self.timeout
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()} {time.time():.0f}\n".encode())
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale_after:
                        self.path.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > deadline:
                    raise LibraryError(f"Another process holds {self.path}. Wait for it, or delete the file if "
                                       f"no refs.py process is running.")
                time.sleep(0.5)

    def __exit__(self, *exc):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def ffprobe(path):
    """Technical properties measured with ffprobe, or None if ffprobe is unavailable or cannot read the file."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                            str(path)], capture_output=True, text=True, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    d = json.loads(r.stdout)
    out = {"container": d.get("format", {}).get("format_name", UNKNOWN),
           "duration_s": round(float(d["format"]["duration"]), 3) if d.get("format", {}).get("duration") else UNKNOWN,
           "streams": []}
    for s in d.get("streams", []):
        st = {"type": s.get("codec_type", UNKNOWN), "codec": s.get("codec_name", UNKNOWN)}
        if s.get("codec_type") == "video":
            st.update(width=s.get("width", UNKNOWN), height=s.get("height", UNKNOWN),
                      frame_rate=s.get("avg_frame_rate", UNKNOWN))
        elif s.get("codec_type") == "audio":
            st.update(sample_rate=int(s["sample_rate"]) if s.get("sample_rate") else UNKNOWN,
                      channels=s.get("channels", UNKNOWN))
        out["streams"].append(st)
    return out


# ---------- the catalog ----------

def empty_catalog():
    return {"schema_version": SCHEMA_VERSION, "references": []}


def load_catalog(root):
    return json.loads((Path(root) / CATALOG_REL).read_text(encoding="utf-8"))


def save_catalog(root, catalog):
    catalog["references"].sort(key=lambda r: r["id"])
    write_json_atomic(Path(root) / CATALOG_REL, catalog)


class Library:
    def __init__(self, root=None):
        self.root = resolve_root(root)
        self.catalog = load_catalog(self.root)
        self.by_id = {r["id"]: r for r in self.catalog["references"]}
        self.by_url = {}
        for r in self.catalog["references"]:
            for u in r.get("source_urls", []) + [r.get("canonical_url", "")]:
                if u and u != UNKNOWN:
                    self.by_url[url_key(u)] = r["id"]

    def ids(self):
        return sorted(self.by_id)

    def find(self, key):
        """Reference ID, original ID or URL -> catalog record, or None."""
        if key in self.by_id:
            return self.by_id[key]
        for r in self.catalog["references"]:
            if key in r.get("original_ids", {}).values():
                return r
        if "://" in key:
            rid = self.by_url.get(url_key(key))
            if rid:
                return self.by_id[rid]
            platform, pid = platform_id_from_url(key)
            if pid:
                return self.by_id.get(ref_id(platform, pid))
        return None

    def get(self, key):
        r = self.find(key)
        if r is None:
            raise ReferenceNotFound(
                f"{key!r} is not in the reference catalog. Add the URL to INBOX.md in {self.root} and run "
                f"`python3 scripts/refs.py intake --fetch-metadata` there; consumers must not download it themselves.")
        return r

    def asset(self, ref, role):
        for a in ref.get("assets", []):
            if a["role"] == role:
                return a
        return None

    def asset_path(self, ref, role, must_exist=True):
        if isinstance(ref, str):
            ref = self.get(ref)
        a = self.asset(ref, role)
        if a is None:
            raise MediaMissing(f"{ref['id']} has no {role!r} asset in the catalog. In {self.root} run "
                               f"`python3 scripts/refs.py sync {ref['id']}` with the step that creates it.")
        p = self.root / Path(*a["path"].split("/"))
        if must_exist and not p.exists():
            raise MediaMissing(f"{ref['id']} {role} is catalogued but missing locally at {p}. Media is not in Git; "
                               f"in {self.root} run `python3 scripts/refs.py status {ref['id']}` and then `sync`.")
        return p

    def availability(self, ref):
        """{role: 'present' | 'missing'} from the local disk (no hashing; use verify for integrity)."""
        out = {}
        for a in ref.get("assets", []):
            out[a["role"]] = "present" if (self.root / Path(*a["path"].split("/"))).exists() else "missing"
        return out

    def describe(self, ref):
        """JSON-ready record for consumers: catalog data plus live availability and absolute paths."""
        d = dict(ref)
        d["availability"] = self.availability(ref)
        d["absolute_paths"] = {a["role"]: str(self.root / Path(*a["path"].split("/"))) for a in ref.get("assets", [])}
        d["library_root"] = str(self.root)
        return d
