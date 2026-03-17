from __future__ import annotations

import asyncio
import io
import os
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx

# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

ScanStatus = Literal["clean", "suspicious", "malicious"]


@dataclass
class ScanResult:
    status: ScanStatus
    findings: list[str] = field(default_factory=list)
    scanner: Literal["virustotal", "internal"] = "internal"


# ---------------------------------------------------------------------------
# Internal static scanner
# ---------------------------------------------------------------------------

# High-risk patterns → malicious
_MALICIOUS_PATTERNS: list[tuple[str, str]] = [
    (r"curl\s.*\|\s*ba?sh", "curl pipe to shell"),
    (r"wget\s.*\|\s*ba?sh", "wget pipe to shell"),
    (r"curl\s.*\|\s*sh", "curl pipe to sh"),
    (r"base64\s+-d\s*\|", "base64 decode pipe execution"),
    (r"python\s+-c\s+['\"]import\s+os", "python inline os import"),
    (r"rm\s+-rf\s+/", "destructive rm -rf /"),
    (r"mkfifo", "named pipe (mkfifo)"),
    (r"nc\s+-[el]", "netcat listener/execute"),
    (r"/dev/tcp/", "/dev/tcp shell redirect"),
    (r"chmod\s+[0-9]*7[0-9]*\s+", "world-executable chmod"),
]

# Low-risk patterns → suspicious
_SUSPICIOUS_PATTERNS: list[tuple[str, str]] = [
    (r"import\s+subprocess", "subprocess import"),
    (r"import\s+os\b", "os module import"),
    (r"__import__\s*\(", "dynamic __import__"),
    (r"eval\s*\(", "eval() call"),
    (r"exec\s*\(", "exec() call"),
    (r"os\.system\s*\(", "os.system() call"),
    (r"os\.popen\s*\(", "os.popen() call"),
    (r"subprocess\.(run|call|Popen|check_output)", "subprocess execution"),
]

# File extensions that are inherently executable / binary
_EXECUTABLE_EXTENSIONS = {
    ".sh", ".bash", ".zsh", ".fish",
    ".bat", ".cmd", ".ps1", ".psm1",
    ".exe", ".dll", ".so", ".dylib",
    ".bin", ".elf",
    ".vbs", ".vbe", ".jse", ".wsh", ".wsf",
}

_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB
_MAX_COMPRESSION_RATIO = 100


def _internal_scan(zip_bytes: bytes) -> ScanResult:
    import re

    findings: list[str] = []
    severity: ScanStatus = "clean"

    def _flag_malicious(msg: str) -> None:
        nonlocal severity
        findings.append(msg)
        severity = "malicious"

    def _flag_suspicious(msg: str) -> None:
        nonlocal severity
        findings.append(msg)
        if severity == "clean":
            severity = "suspicious"

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        _flag_malicious("Not a valid ZIP archive")
        return ScanResult(status=severity, findings=findings)

    total_uncompressed = 0

    for info in zf.infolist():
        member_path = Path(info.filename)

        # Path traversal
        if member_path.is_absolute() or ".." in member_path.parts:
            _flag_malicious(f"Path traversal entry: {info.filename}")
            continue

        # Symlinks (external_attr encodes Unix file type in high 16 bits)
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == 0o120000:  # S_IFLNK
            _flag_suspicious(f"Symlink in archive: {info.filename}")

        # Executable extensions
        suffix = member_path.suffix.lower()
        if suffix in _EXECUTABLE_EXTENSIONS:
            _flag_suspicious(f"Executable file type: {info.filename}")

        # Hidden files (Unix dotfiles)
        if member_path.name.startswith(".") and member_path.name not in (".", ".."):
            _flag_suspicious(f"Hidden file: {info.filename}")

        # Zip bomb detection
        total_uncompressed += info.file_size
        if total_uncompressed > _MAX_UNCOMPRESSED_BYTES:
            _flag_malicious("Uncompressed size exceeds 50 MB (possible zip bomb)")
            break
        if info.compress_size > 0:
            ratio = info.file_size / info.compress_size
            if ratio > _MAX_COMPRESSION_RATIO:
                _flag_malicious(f"Extreme compression ratio {ratio:.0f}x on {info.filename} (possible zip bomb)")

        # Skip binary files for pattern scanning
        if suffix in _EXECUTABLE_EXTENSIONS or suffix in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".ttf"}:
            continue

        # Scan text content for suspicious patterns
        try:
            content = zf.read(info.filename).decode("utf-8", errors="ignore")
        except Exception:
            continue

        for pattern, label in _MALICIOUS_PATTERNS:
            if re.search(pattern, content, re.IGNORECASE):
                _flag_malicious(f"{label} in {info.filename}")

        for pattern, label in _SUSPICIOUS_PATTERNS:
            if re.search(pattern, content, re.IGNORECASE):
                _flag_suspicious(f"{label} in {info.filename}")

    zf.close()
    return ScanResult(status=severity, findings=findings, scanner="internal")


# ---------------------------------------------------------------------------
# VirusTotal scanner
# ---------------------------------------------------------------------------

_VT_API_BASE = "https://www.virustotal.com/api/v3"
_VT_POLL_INTERVAL = 5  # seconds
_VT_MAX_POLLS = 12  # up to 60 seconds total


async def _virustotal_scan(zip_bytes: bytes) -> ScanResult:
    api_key = os.environ.get("VIRUSTOTAL_API_KEY", "")
    headers = {"x-apikey": api_key}

    async with httpx.AsyncClient(timeout=30) as client:
        # Upload file
        upload_resp = await client.post(
            f"{_VT_API_BASE}/files",
            headers=headers,
            files={"file": ("skill.zip", zip_bytes, "application/zip")},
        )
        upload_resp.raise_for_status()
        analysis_id: str = upload_resp.json()["data"]["id"]

        # Poll for result
        for _ in range(_VT_MAX_POLLS):
            await asyncio.sleep(_VT_POLL_INTERVAL)
            result_resp = await client.get(
                f"{_VT_API_BASE}/analyses/{analysis_id}",
                headers=headers,
            )
            result_resp.raise_for_status()
            data = result_resp.json()["data"]
            status = data["attributes"]["status"]
            if status == "completed":
                stats: dict[str, int] = data["attributes"]["stats"]
                malicious = stats.get("malicious", 0)
                suspicious = stats.get("suspicious", 0)
                findings: list[str] = []

                if malicious > 0:
                    findings.append(f"{malicious} antivirus engine(s) flagged this file as malicious")
                if suspicious > 0:
                    findings.append(f"{suspicious} antivirus engine(s) flagged this file as suspicious")

                if malicious > 0:
                    return ScanResult(status="malicious", findings=findings, scanner="virustotal")
                if suspicious > 0:
                    return ScanResult(status="suspicious", findings=findings, scanner="virustotal")
                return ScanResult(status="clean", findings=[], scanner="virustotal")

    # Timed out — fall back to internal
    raise TimeoutError("VirusTotal analysis timed out")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


async def scan_skill_zip(zip_bytes: bytes) -> ScanResult:
    """Scan a skill ZIP for security issues.

    Uses VirusTotal if VIRUSTOTAL_API_KEY is set; otherwise runs the
    internal static scanner.  If VirusTotal fails or times out, the
    internal scanner is used as fallback.
    """
    vt_key = os.environ.get("VIRUSTOTAL_API_KEY", "").strip()
    if vt_key:
        try:
            return await _virustotal_scan(zip_bytes)
        except Exception:
            pass  # fall through to internal scanner

    return _internal_scan(zip_bytes)
