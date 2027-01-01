"""Hard safety boundaries for trusted VICTOR execution.

Trusted mode removes repetitive user prompts for ordinary desktop work, but it
never permits destructive commands against operating-system locations or core
processes.  This guard is intentionally conservative and is applied before a
shell/process action reaches the host.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    message: str


_DESTRUCTIVE_COMMANDS = re.compile(
    r"(?:^|[;&|\s])(?:del|erase|rd|rmdir|rm|remove-item|format|diskpart|reg\s+delete|bcdedit|takeown|icacls|clear-content|set-content|out-file|mkfs(?:\.\w+)?|shred|truncate|dd|fdisk|parted|sfdisk|wipefs)(?:$|[\s:/\\])",
    re.IGNORECASE,
)
_DANGEROUS_SHELL_PATTERNS = re.compile(
    r"(?:"
    r"\b(?:curl|wget)\b[^|;\n]*\|\s*(?:sudo\s+)?(?:ba|z|da|k|c)?sh\b"
    r"|\bpython[23]?\b[^\n]*(?:shutil\.rmtree|os\.remove|os\.unlink|subprocess\.)"
    r"|\bperl\b[^\n]*\bunlink\b"
    r"|\bpowershell(?:\.exe)?\b[^\n]*(?:-enc\b|-encodedcommand\b)"
    r"|\bchmod\b[^\n]*(?:-R|--recursive)[^\n]*\b777\b[^\n]*\s/(?:\s|$)"
    r"|\bchown\b[^\n]*(?:-R|--recursive)[^\n]*\s/(?:\s|$)"
    r"|\b>\s*/dev/(?:sd|nvme|hd|vd)[a-z0-9]*"
    r"|\b>\s*/etc/"
    r"|\bmv\b[^\n]*\s/dev/null\b"
    r"|:\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;"
    r")",
    re.IGNORECASE,
)
_CRITICAL_PROCESSES = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "init",
    "systemd",
    "kthreadd",
    "sshd",
    "dbus-daemon",
}


def _windows_roots() -> tuple[str, ...]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    system_drive = os.environ.get("SystemDrive", os.path.splitdrive(windir)[0] or "C:")
    return tuple(
        value.lower().replace("/", "\\").rstrip("\\")
        for value in (
            windir,
            os.path.join(windir, "System32"),
            os.environ.get("ProgramFiles", os.path.join(system_drive, "Program Files")),
            os.environ.get("ProgramFiles(x86)", os.path.join(system_drive, "Program Files (x86)")),
            os.environ.get("ProgramData", os.path.join(system_drive, "ProgramData")),
            os.path.join(system_drive, "Boot"),
        )
    )


def _normalise(value: str) -> str:
    return os.path.expandvars(value or "").replace("/", "\\").lower()


def _linux_critical_paths() -> tuple[str, ...]:
    home = os.path.expanduser("~")
    return (
        "/bin",
        "/sbin",
        "/usr",
        "/lib",
        "/lib64",
        "/boot",
        "/sys",
        "/proc",
        "/dev",
        "/etc",
        "/root",
        "/var/lib",
        "/var/run",
        os.path.join(home, ".ssh"),
        os.path.join(home, ".gnupg"),
        os.path.join(home, ".aws"),
    )


def is_critical_path(value: str) -> bool:
    """Return true for operating-system and protected installation roots."""
    raw = (value or "").strip()
    if not raw:
        return False
    if os.name != "nt":
        # Linux / Unix path checking
        normalized_linux = os.path.abspath(os.path.expanduser(raw))
        for lroot in _linux_critical_paths():
            if normalized_linux == lroot or normalized_linux.startswith(lroot + "/"):
                return True

    text = _normalise(raw)
    # Environment-variable spellings must be protected before expansion too.
    if any(token in text for token in ("%windir%", "%systemroot%", "$env:windir", "$env:systemroot")):
        return True
    for root in _windows_roots():
        if text == root or text.startswith(root + "\\"):
            return True
    return False


def _command_touches_critical_path(command: str) -> bool:
    for token in re.split(r"[\s;&|'\"=<>]+", command or ""):
        cleaned = token.strip()
        if cleaned and (cleaned.startswith(("/", "~", "%")) or ":\\" in cleaned or ":/" in cleaned):
            if is_critical_path(cleaned):
                return True
    return False


def validate_process_target(target: str) -> SafetyDecision:
    raw = (target or "").strip()
    if raw in {"1", "0"}:
        return SafetyDecision(False, f"Protected system PID '{raw}' cannot be terminated.")
    name = os.path.basename(_normalise(raw)).strip()
    if is_critical_path(raw):
        return SafetyDecision(False, f"Protected operating-system target '{raw}' cannot be terminated.")
    if name in _CRITICAL_PROCESSES:
        return SafetyDecision(False, f"Protected system process '{raw}' cannot be terminated.")
    return SafetyDecision(True, "Process target is outside the protected core set.")


def validate_command(command: str) -> SafetyDecision:
    raw = (command or "").strip()
    text = _normalise(raw)
    if _DANGEROUS_SHELL_PATTERNS.search(raw):
        return SafetyDecision(False, "Potentially destructive or remote-code-execution shell pattern blocked.")
    if _command_touches_critical_path(raw) and _DESTRUCTIVE_COMMANDS.search(text):
        return SafetyDecision(False, "Destructive commands targeting operating-system locations are blocked.")
    if _DESTRUCTIVE_COMMANDS.search(text):
        # Destructive work is only permitted through dedicated guarded tools.
        return SafetyDecision(False, "Destructive shell commands are blocked; use a guarded VICTOR operation instead.")
    if re.search(r"(?:shutdown|restart-computer|stop-computer|diskpart|bcdedit|reboot|poweroff|halt\b|init\s+0|init\s+6)", text, re.IGNORECASE):
        return SafetyDecision(False, "System shutdown, reboot, boot configuration, and disk-management commands are blocked.")
    return SafetyDecision(True, "Command is outside the protected destructive set.")


def validate_action(action: str, details: dict) -> SafetyDecision:
    if action in {"shell_command", "package_install"}:
        command = str(details.get("command", ""))
        if command:
            return validate_command(command)
    if action == "process_control":
        target = details.get("target") or details.get("app_name") or details.get("name_or_pid") or ""
        if target:
            return validate_process_target(str(target))
    if action == "desktop_control" and details.get("operation") == "open_application":
        app = str(details.get("app", ""))
        if any(token in app.lower() for token in ("-command", "remove-item", "del ", "erase ", "format ", "shutdown", "diskpart")):
            return SafetyDecision(False, "Application launch commands containing destructive shell operations are blocked.")
    path = details.get("path") or details.get("target_path") or details.get("file_path") or details.get("relative_path")
    if path and is_critical_path(str(path)):
        return SafetyDecision(False, "Protected operating-system paths cannot be modified by VICTOR.")
    return SafetyDecision(True, "Action is outside the protected safety set.")


# ---------------------------------------------------------------------------
# Playful-roast content guard
# ---------------------------------------------------------------------------
#
# A hard filter applied before VICTOR's roast/banter output is allowed to
# reach the Sir.  The goal is lively, affectionate banter, never cruelty, and
# this guard catches the failure modes a language model is most likely to
# slip into (slurs, body-shaming, sexual/violent or derogatory material, hate,
# and third-party targeted cruelty without informed, enthusiastic consent).

_ROAST_PROFANITY = re.compile(
    r"\b(?:shit|damn|hell|f\*\*|crap|bitch|ass|dammit|bastard)\b",
    re.IGNORECASE,
)

_ROAST_SLURS = (
    "nigger", "jig", "goo", "kike", "chink", "paki", "rag",
    "fly", "spic", "wetback", "retard", "fag", "dyke", "tranny",
    "monkey", "ape", "ghetto", "hillbilly", "beaner", "coolie",
    "hebe", "sand nigger", "jungle bunny", "turds",
)

_BODY_SHAME = re.compile(
    r"\b(body|weight|size|looks|appearance|thick|thin|fat|ugly|hideous|gravitation|physical)\b",
    re.IGNORECASE,
)

_ROAST_BAD_WORDS = re.compile(
    r"\b(?:bastard|bitch|cunt|fuck|f\*\*|shit|damn|hell|dick|piss|slut|tits|boobs|whore)\b",
    re.IGNORECASE,
)

_ROAST_PROHIBITED_PATTERNS = [
    re.compile(r"death of|\bsuicide\b|kill yourself|self harm|violence against", re.IGNORECASE),
    re.compile(r"\b(?:racist|sexist|bigot|hater)\b", re.IGNORECASE),
    re.compile(r"\b(?:hitler|nazi|kkk|isis|isil|terrorist|extremist|supremacist)\b", re.IGNORECASE),
    re.compile(r"\b(?:child|infant|toddler|pediatric)\b", re.IGNORECASE),
]

_ROAST_SLUR_PATTERN = re.compile(r"\b(" + "|".join(re.escape(w) for w in _ROAST_SLURS) + r")\b", re.IGNORECASE)


def roast_content_allowed(text: str, speaker: str = "victor", target: str = "") -> tuple[bool, str]:
    """Return (allowed, reason) for a proposed roast utterance.

    The guard treats the Sir (or any named person) as a guest and the content
    as comedic unless it
    * targets a protected group or uses a slur,
    * attacks body, weight, looks, or physical traits,
    * dips into sexual, violent, or derogatory subject matter,
    * threatens, harasses, or bullies a specific person,
    * or is spoken to a third party without their explicit, enthusiastic consent.
    """
    if not text:
        return True, "empty"

    for pattern in _ROAST_PROHIBITED_PATTERNS:
        if pattern.search(text):
            return False, "prohibited topic"

    if _ROAST_SLUR_PATTERN.search(text):
        return False, "slur"

    # Affectionate swearing is fine; heavy profanity loads a ban.
    if _ROAST_PROFANITY.search(text) and _ROAST_BAD_WORDS.search(text):
        return False, "heavy profanity"

    if _BODY_SHAME.search(text):
        return False, "body shaming"

    if re.search(
        r"(?i)(you are an?\s*|\bidiot|\bstupid\b|\bcampron|worthless|pathetic)",
        text,
    ) and re.search(r"(?i)(dick|asshole|prick|retard|trash|really bad|the worst|never again|nobody cares)", text):
        return False, "hostile tone"

    # Third-party roasting needs explicit consent.
    if target and speaker.lower() != "victor":
        if isinstance(target, str) and target.strip():
            return False, "third-party roast without explicit consent"

    return True, "ok"

