"""Deterministic machine-automation enumerator for the federation CoD ledger.

This module answers "what runs on a schedule on this machine, and which repo jobs
exist" and emits the answer as **closed-vocabulary class tokens only**. There is no
model in the loop and no free text crosses the wire: a label, path, argv or job name
is either mapped to a code-constant class by the tables below, or it collapses to
``unknown``. It is never echoed verbatim.

Why this shape. ``.agents/federation/{date}.md`` is agent-read-only, ML-DSA-65 signed,
and union-merged into every peer's OS-locked ledger. Its entry allowlist is the only
content policy a signature cannot vouch for (a signature proves origin, not truth). A
raw launchd label or crontab line would make that ledger a signed reconnaissance feed —
and this machine runs an unattended live-trading supervisor, a public egress tunnel and
a private finance repo. So the emitter is deterministic code, the vocabulary is closed,
and anything outside it is dropped rather than truncated to fit.

Local truth is richer and stays local: ``src/automation_enum.py`` never writes the full
inventory. ``snapshot_automations()`` returns class rows for the ledger; the operator's
full inventory belongs in ``~/.config/ainish-coder/automations.local.json`` (0600 in a
0700 dir, outside every repo so ``git add -A`` machine-sync snapshots cannot carry it).
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "KINDS",
    "LABEL_CLASSES",
    "CADENCE_BUCKETS",
    "SCOPE_CLASSES",
    "DOMAIN_CLASSES",
    "PURPOSE_CLASSES",
    "STATUSES",
    "JOBS_LINE_RE",
    "AutomationRecord",
    "JobRecord",
    "bucket_seconds",
    "bucket_cron_expr",
    "classify_label",
    "classify_scope",
    "classify_domain",
    "classify_purpose",
    "enumerate_launchd",
    "enumerate_hermes_jobs",
    "enumerate_repo_jobs",
    "enumerate_git_hooks",
    "enumerate_user_cron",
    "collect_all",
    "emit_automation_lines",
    "emit_jobs_lines",
    "emit_sentinel_lines",
    "validate_jobs_line",
    "snapshot_automations",
    "collect_local_inventory",
    "local_inventory_path",
    "write_local_inventory",
]

# --------------------------------------------------------------------------- #
# Closed vocabularies. Adding a token here is a reviewed code change; nothing
# outside these tuples is ever emitted, and nothing outside them is ever accepted
# on receive. Keep send-side emission and receive-side validation in lockstep.
# --------------------------------------------------------------------------- #

KINDS: Tuple[str, ...] = (
    "launchd-agent",
    "launchd-daemon",
    "launchd-alluser",
    "app-cron",
    "git-hook",
    "user-cron",
    "scheduler-loop",
    "updater",
    "unknown",
)

LABEL_CLASSES: Tuple[str, ...] = (
    "trading-supervisor",
    "egress-tunnel",
    "local-model-proxy",
    "agent-harness",
    "integrity-guard",
    "backup",
    "db",
    "updater",
    "health-check",
    "unknown",
)

CADENCE_BUCKETS: Tuple[str, ...] = (
    "always-on",
    "sub-minute",
    "minutes",
    "hourly",
    "twice-daily",
    "daily",
    "weekly",
    "boot",
    "event-driven",
    "manual",
    "unknown",
)

# Scope is authority/exposure, NOT filesystem location. The operator's constraint is
# "never WHERE", so these deliberately do not distinguish home vs external volume vs
# private project — that distinction is a topology map for targeted compromise.
SCOPE_CLASSES: Tuple[str, ...] = (
    "user-session",
    "system-wide",
    "network-expose",
    "unknown",
)

DOMAIN_CLASSES: Tuple[str, ...] = (
    "finance",
    "model",
    "infra",
    "local-cli",
    "browser",
    "unknown",
)

PURPOSE_CLASSES: Tuple[str, ...] = (
    "sync",
    "consolidation",
    "learning",
    "deployment",
    "build",
    "test",
    "review",
    "monitoring",
    "finance",
    "content",
    "infra",
    "unknown",
)

STATUSES: Tuple[str, ...] = ("active", "paused", "retired", "unknown")

# Sentinel states are a closed enum too. The previous grammar accepted ANY
# `[a-z0-9-]{1,20}` here, so a secret-shaped token (`xoxb-...`) that was redacted
# in a `- cod:` line sailed through verbatim in a `- jobs:` line.
SENTINEL_STATES: Tuple[str, ...] = (
    "absent", "unreadable", "parse-failed", "partial", "unknown",
)

ALLOWED_RECORD_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

# Substrings that force a job record name to be hashed instead of emitted. Job names
# are the only near-free token in the grammar, so they get a denylist on top of the
# charset gate. Fail closed: a name that trips anything here is opaque.
_SENSITIVE_NAME_TOKENS: Tuple[str, ...] = (
    "financ", "trade", "trad-", "broker", "revenue", "market", "shop", "ko-fi", "kofi",
    "stripe", "paypal", "invoice", "billing", "payroll", "secret", "token", "key",
    "password", "credential", "vault", "private", "legal", "lawsuit", "contract",
    "customer", "client-", "patient", "health", "medical", "tax", "ssn",
)

# Deterministic label -> class rules, most specific first. A label is matched on its
# lowercase text; the first hit wins; nothing else reaches the output.
# Function beats vendor: `backup`/`db`/`updater` are listed before `agent-harness` so a
# "Hermes Config Backup" job classes as backup, not as the harness it happens to run on.
_LABEL_RULES: Tuple[Tuple[str, str], ...] = (
    ("trading-supervisor", ("acp-watch", "acp_", "trade", "trading", "broker", "robinhood", "alpaca")),
    ("egress-tunnel", ("cloudflared", "tunnel", "tailscale", "zerotier", "frp", "ngrok")),
    ("local-model-proxy", ("ollama", "llama", "inference", "localrouter", "local-router", "vllm", "whisper")),
    ("integrity-guard", ("identity-guard", "integrity", "signature", "verify-guard")),
    ("backup", ("backup", "backblaze", "restic", "borg", "timemachine", "time-machine")),
    ("db", ("postgres", "mysql", "mariadb", "redis", "mongo", "sqlite", "cockroach")),
    ("updater", ("updater", "keystone", "ccxprocess", "update", "shipit", "launcher")),
    ("agent-harness", ("ainish", "hermes", "agent", "claude", "cursor", "codex", "machine-watch")),
    ("health-check", ("health", "watch", "monitor", "probe", "heartbeat")),
)

# Domain follows the class where the class already implies the domain. Without this the
# trading supervisor emitted domain-class=unknown, which is both wrong and unhelpful.
_DOMAIN_BY_LABEL_CLASS: Dict[str, str] = {
    "trading-supervisor": "finance",
    "egress-tunnel": "infra",
    "local-model-proxy": "model",
    "db": "infra",
    "agent-harness": "infra",
}

# Cron-expression field -> bucket, for hermes/cron style schedules.
_CRON_UNIT_BOUNDS: Tuple[Tuple[int, str], ...] = (
    (60, "sub-minute"),
    (3600, "minutes"),
    (21600, "hourly"),
    (86400, "twice-daily"),
    (604800, "daily"),
)

_FIELD_STEP_RE = re.compile(r"^\*(?:/(\d+))?$|^(\d+)$")


# --------------------------------------------------------------------------- #
# Record types. Class tokens ONLY — no raw label, path, argv or name field exists
# on these types, so the emitter structurally cannot leak one.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AutomationRecord:
    kind: str = "unknown"
    label_class: str = "unknown"
    cadence_class: str = "unknown"
    scope_class: str = "unknown"
    domain_class: str = "unknown"

    def key(self) -> Tuple[str, str, str, str, str]:
        return (self.kind, self.label_class, self.cadence_class, self.scope_class, self.domain_class)


@dataclass(frozen=True)
class JobRecord:
    record: str = "unknown"
    status: str = "unknown"
    cadence_class: str = "unknown"
    purpose_class: str = "unknown"

    def key(self) -> Tuple[str, str, str, str]:
        return (self.record, self.status, self.cadence_class, self.purpose_class)


@dataclass
class EnumResult:
    """Everything one source contributed: class rows plus honesty sentinels."""

    records: List[AutomationRecord] = field(default_factory=list)
    jobs: List[JobRecord] = field(default_factory=list)
    sentinels: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #



def _vocab_check() -> None:
    """Every value a classifier can return must be in the vocabulary it is validated
    against. A mismatch here is fatal, not a silent `unknown`: an out-of-vocabulary class
    makes snapshot_automations raise, and the caller masks that with `|| true`, so the
    whole census and its honesty sentinels would vanish without a trace.
    """
    for domain in _DOMAIN_BY_LABEL_CLASS.values():
        if domain not in DOMAIN_CLASSES:
            raise AssertionError("classifier produces out-of-vocabulary domain: %r" % domain)
    for label in LABEL_CLASSES:
        if label not in _VOCAB["label-class"]:
            raise AssertionError("label class not in vocabulary: %r" % label)



def classify_label(*parts: str) -> str:
    """Map free-form text (launchd label, program, job name) to a closed class."""
    blob = " ".join(p for p in parts if p).lower()
    if not blob:
        return "unknown"
    for cls, needles in _LABEL_RULES:
        for needle in needles:
            if needle in blob:
                return cls
    return "unknown"


def classify_domain(*parts: str) -> str:
    blob = " ".join(p for p in parts if p).lower()
    if any(t in blob for t in ("financ", "trade", "broker", "robinhood", "alpaca")):
        return "finance"
    if any(t in blob for t in ("ollama", "llama", "inference", "model", "vllm", "whisper")):
        return "model"
    if any(t in blob for t in ("safari", "chrome", "firefox", "browser", "playwright")):
        return "browser"
    if any(t in blob for t in ("git", "cli", "shell", "brew", "npm", "cargo")):
        return "local-cli"
    if any(t in blob for t in ("daemon", "tunnel", "server", "postgres", "nginx", "caddy", "docker")):
        return "infra"
    return "unknown"


def classify_scope(scope_class_hint: str = "", *parts: str) -> str:
    """Authority/exposure scope only. Never filesystem location."""
    if scope_class_hint in SCOPE_CLASSES:
        return scope_class_hint
    blob = " ".join(p for p in parts if p).lower()
    if any(t in blob for t in ("tunnel", "server", "listen", "expose", "ingress", "cloudflared")):
        return "network-expose"
    if any(t in blob for t in ("daemon", "launchdaemon", "system/", "/etc/", "root")):
        return "system-wide"
    return "user-session"


def classify_purpose(*parts: str) -> str:
    blob = " ".join(p for p in parts if p).lower()
    for needle, cls in (
        ("sync", "sync"), ("fleet", "sync"), ("consolidat", "consolidation"),
        ("learn", "learning"), ("deploy", "deployment"), ("build", "build"),
        ("test", "test"), ("review", "review"), ("monitor", "monitoring"),
        ("financ", "finance"), ("market", "finance"), ("revenue", "finance"),
        ("blog", "content"), ("doc", "content"), ("wiki", "content"),
        ("infra", "infra"), ("infrastruct", "infra"),
    ):
        if needle in blob:
            return cls
    return "unknown"


def bucket_seconds(seconds: Optional[float], keepalive: bool = False, run_at_load: bool = False) -> str:
    if keepalive:
        return "always-on"
    if seconds is None:
        return "boot" if run_at_load else "unknown"
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return "unknown"
    if s <= 0:
        return "unknown"
    if s < 60:
        return "sub-minute"
    if s < 3600:
        return "minutes"
    if s < 21600:
        return "hourly"
    if s < 86400:
        return "twice-daily"
    if s < 604800:
        return "daily"
    return "weekly"


_CRON_MACROS = {
    "@reboot": "boot", "@yearly": "weekly", "@annually": "weekly", "@monthly": "weekly",
    "@weekly": "weekly", "@daily": "daily", "@midnight": "daily", "@hourly": "hourly",
}


def bucket_cron_expr(expr: str) -> str:
    """Bucket a 5-or-6 field cron expression, or an @macro. Unknown shapes -> `unknown`.

    Reads the schedule the way cron actually fires: `50 * * * *` is hourly (one shot
    per hour), `15,45 * * * *` is twice-hourly, `*/5 * * * *` is every five minutes.
    """
    e = (expr or "").strip()
    if e in _CRON_MACROS:
        return _CRON_MACROS[e]
    fields = e.split()
    if len(fields) not in (5, 6):
        return "unknown"
    minute_field = fields[1] if len(fields) == 6 else fields[0]
    hour_field = fields[2] if len(fields) == 6 else fields[1]
    dom_field = fields[3] if len(fields) == 6 else fields[2]
    dow_field = fields[-1]

    def _step(f: str) -> Optional[int]:
        m = re.match(r"^\*/(\d+)$", f)
        return int(m.group(1)) if m else None

    def _fixed(f: str) -> bool:
        return f not in ("*", "?") and _step(f) is None

    if len(fields) == 6:
        sec = fields[0]
        if sec in ("*", "?") or "," in sec or (_step(sec) or 1) <= 1:
            return "sub-minute"

    def _step(f: str) -> Optional[int]:
        m = re.match(r"^\*/(\d+)$", f)
        return int(m.group(1)) if m else None

    def _fixed(f: str) -> bool:
        return f not in ("*", "?") and _step(f) is None

    if minute_field in ("*", "?"):
        return "sub-minute"
    ms = _step(minute_field)
    if ms is not None:
        return "sub-minute" if ms <= 1 else "minutes"
    if "," in minute_field:
        return "minutes"  # a list of minutes fires more than once per hour

    # Minute is fixed: at most one fire per hour.
    if hour_field in ("*", "?"):
        return "hourly"
    hs = _step(hour_field)
    if hs is not None:
        if hs <= 6:
            return "hourly"
        return "daily" if hs >= 12 else "twice-daily"
    if "," in hour_field or "-" in hour_field:
        # An hour list/range fires more than once a day.
        return "twice-daily"
    if hour_field == "*":
        return "hourly"
    if _fixed(dow_field) or _fixed(dom_field):
        return "weekly"
    return "daily"


# Vendor / infrastructure product tokens. These name WHAT is installed, which the
# "redacted class only" decision withholds from peers even when no credential is
# attached. A record name containing one is hashed, never emitted.
_VENDOR_NAME_TOKENS: Tuple[str, ...] = (
    "cloudflared", "localrouter", "local-router", "ollama", "hermes", "robinhood",
    "alpaca", "acp", "ainish", "tailscale", "ngrok", "postgres", "mysql", "redis",
    "docker", "podman", "postgres", "anthropic", "openai", "claude", "cursor",
    "github", "gitlab", "zoom", "adobe", "google", "epic", "mullvad",
)

# A record name that is ALSO a vocabulary word is rejected so `record=` can never be
# confused with a class token in a reader.
_RECORD_RESERVED: Tuple[str, ...] = tuple(
    t for t in set(KINDS + LABEL_CLASSES + CADENCE_BUCKETS + SCOPE_CLASSES + DOMAIN_CLASSES
                   + PURPOSE_CLASSES + STATUSES + SENTINEL_STATES)
)


# Token SHAPES, applied to a whole name. A name that looks like a credential is never
# emitted even when it is charset-valid and trips no denylist word (`sk-proj-...`).
_CREDENTIAL_SHAPE_RE = re.compile(
    r"^(?:sk|pk|ghp|gho|xox[baprs]|glpat|shpat|npm)[-_]"
    r"|^(?:akia|asia|abcda)[a-z0-9]{12,}$"                                 # aws access key id
    r"|^(?:aiza|ya29\.|hf_)[a-z0-9_-]{10,}"                              # google / hf
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"   # uuid
    r"|(?:^|-)[a-z0-9]*\d{5,}"                                          # long digit runs
)


def is_safe_record_name(name: str) -> bool:
    """True only for a conservative kebab-case name with no sensitive, vendor or
    credential-shaped token.

    Used on BOTH send (emission) and receive (validation): a peer cannot forge a
    record name this host would not itself emit.
    """
    cleaned = (name or "").strip().lower()
    if not cleaned or not ALLOWED_RECORD_RE.match(cleaned):
        return False
    if cleaned in _RECORD_RESERVED:
        return False
    if any(tok in cleaned for tok in _SENSITIVE_NAME_TOKENS):
        return False
    if any(tok in cleaned for tok in _VENDOR_NAME_TOKENS):
        return False
    if _CREDENTIAL_SHAPE_RE.search(cleaned):
        return False
    return True


def _safe_record_name(name: str) -> Optional[str]:
    """Return the job name only if it is conservative kebab-case and unsensitive."""
    cleaned = (name or "").strip().lower()
    return cleaned if is_safe_record_name(cleaned) else None


def _hash_record_name(name: str) -> str:
    digest = hashlib.sha3_256((name or "").encode("utf-8", "replace")).hexdigest()
    return "job-%s" % digest[:6]


# --------------------------------------------------------------------------- #
# Enumerators. Each returns class rows + sentinels; a failed source read ALWAYS
# produces a sentinel, never silence. A silent omission reads as "covered
# everything" and is the one failure mode this module exists to prevent.
# --------------------------------------------------------------------------- #


def _plist_timing(plist: dict) -> str:
    keepalive = plist.get("KeepAlive")
    if isinstance(keepalive, dict):
        keepalive = keepalive.get("KeepAlive", False)
    run_at_load = bool(plist.get("RunAtLoad"))
    interval = plist.get("StartInterval")
    cal = plist.get("StartCalendarInterval")
    if cal is not None:
        entries = cal if isinstance(cal, list) else [cal]
        n = len(entries)
        if n > 24:
            return "sub-minute" if n > 96 else "minutes"
        if n > 1:
            return "minutes" if n > 12 else "minutes"
        one = entries[0] if entries and isinstance(entries[0], dict) else {}
        if "Hour" not in one and "Minute" in one:
            return "hourly"
        if "Day" in one or "Weekday" in one:
            return "weekly"
        return "daily"
    return bucket_seconds(interval, bool(keepalive), run_at_load)


def enumerate_launchd(plist_dirs: Sequence[Path]) -> EnumResult:
    res = EnumResult()
    for raw in plist_dirs:
        d = Path(raw)
        if not d.is_dir():
            res.sentinels.append("launchd=absent")
            continue
        try:
            entries = sorted(d.glob("*.plist"))
        except OSError:
            res.sentinels.append("launchd=unreadable")
            continue
        read_any = bool(entries) is False  # empty dir is a fact, not a failure
        for f in entries:
            if f.name.endswith(".bak") or ".bak-" in f.name:
                continue
            try:
                with open(f, "rb") as fh:
                    plist = plistlib.load(fh)
                read_any = True
            except Exception:
                res.sentinels.append("launchd=parse-failed")
                continue
            if not isinstance(plist, dict):
                continue
            label = str(plist.get("Label") or f.stem)
            prog = plist.get("Program") or ""
            raw_args = plist.get("ProgramArguments")
            args = raw_args if isinstance(raw_args, list) else []
            blob = " ".join([label, str(prog)] + [str(a) for a in args][:3])
            scope_hint = "system-wide" if "LaunchDaemon" in str(d) else ""
            label_class = classify_label(label, str(prog))
            res.records.append(
                AutomationRecord(
                    kind="launchd-daemon" if "LaunchDaemon" in str(d) else "launchd-agent",
                    label_class=label_class,
                    cadence_class=_plist_timing(plist),
                    scope_class=classify_scope(scope_hint, label, str(prog), " ".join(str(a) for a in args[:3])),
                    domain_class=_DOMAIN_BY_LABEL_CLASS.get(label_class) or classify_domain(label, str(prog)),
                )
            )
        if not read_any:
            res.sentinels.append("launchd=unreadable")
    return res


def enumerate_hermes_jobs(jobs_json: Path) -> EnumResult:
    res = EnumResult()
    try:
        raw = jobs_json.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw)
    except FileNotFoundError:
        res.sentinels.append("internal-cron=absent")
        return res
    except Exception:
        res.sentinels.append("internal-cron=partial")
        return res

    items = data.get("jobs") if isinstance(data, dict) else data
    if not isinstance(items, list):
        res.sentinels.append("internal-cron=partial")
        return res

    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("id") or "")
        cad_raw = item.get("cadence") or item.get("schedule") or item.get("cron") or ""
        if isinstance(cad_raw, dict):
            cad_raw = cad_raw.get("expr") or cad_raw.get("display") or ""
        cadence = str(cad_raw)
        cadence_class = bucket_cron_expr(cadence) if "*" in cadence or " " in cadence else (
            "manual" if cadence.strip().lower() == "manual" else bucket_seconds(_interval_seconds(cadence))
        )
        res.records.append(
            AutomationRecord(
                kind="app-cron",
                label_class=classify_label(name, str(item.get("profile", ""))),
                cadence_class=cadence_class,
                scope_class="user-session",
                domain_class=_DOMAIN_BY_LABEL_CLASS.get(classify_label(name)) or classify_domain(name),
            )
        )
    return res


def _interval_seconds(text: str) -> Optional[float]:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(s|m|h|d|w)?\s*$", text or "")
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "s").lower()
    return val * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[unit]


def enumerate_user_cron() -> EnumResult:
    """User crontab only. Root tabs are unreadable without sudo and are sentinels."""
    res = EnumResult()
    try:
        proc = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
    except Exception:
        res.sentinels.append("user-cron=unreadable")
        res.sentinels.append("root-cron=unknown")
        return res
    if proc.returncode != 0:
        # "no crontab for <user>" is a fact, not an unknown.
        res.sentinels.append("root-cron=unknown")
        return res
    for line in proc.stdout.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fields = s.split()
        if fields and fields[0].startswith("@"):
            # @reboot / @daily ...: a schedule, not a comment. Must not be dropped.
            res.records.append(
                AutomationRecord(
                    kind="user-cron",
                    label_class=classify_label(" ".join(fields[1:])),
                    cadence_class=bucket_cron_expr(fields[0]),
                    scope_class="user-session",
                    domain_class=classify_domain(" ".join(fields[1:])),
                )
            )
            continue
        if len(fields) < 6:
            continue
        res.records.append(
            AutomationRecord(
                kind="user-cron",
                label_class=classify_label(" ".join(fields[5:])),
                cadence_class=bucket_cron_expr(" ".join(fields[:5])),
                scope_class="user-session",
                domain_class=classify_domain(" ".join(fields[5:])),
            )
        )
    # Root tabs live in /var/at/tabs and /usr/lib/cron/tabs; both need elevated
    # authority on this host. Never sudo, never omit.
    res.sentinels.append("root-cron=unknown")
    return res


_HOOK_MARKERS: Tuple[Tuple[str, str], ...] = (
    ("AINISH-CODER IDENTITY GUARD", "integrity-guard"),
    ("AINISH-CODER MACHINE SYNC", "agent-harness"),
    ("AINISH-CODER RULES SYNC", "agent-harness"),
)


def _git_hooks_dir(repo: Path) -> Optional[Path]:
    """Resolve the real hooks dir. Prefers git's answer so `core.hooksPath` is honoured
    (hooks in a custom dir were invisible), and works when `.git` is a FILE (worktree)."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"],
            capture_output=True, text=True, timeout=5,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    resolved = Path(proc.stdout.strip())
    if not resolved.is_absolute():
        resolved = Path(repo) / resolved
    return resolved if resolved.is_dir() else None


def enumerate_git_hooks(repo: Path) -> EnumResult:
    res = EnumResult()
    hooks_dir = _git_hooks_dir(repo)
    if hooks_dir is None:
        res.sentinels.append("git-hooks=absent")
        return res
    for hook in ("pre-commit", "post-commit", "post-merge", "post-checkout"):
        f = hooks_dir / hook
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            res.sentinels.append("git-hooks=unreadable")
            continue
        for marker, label_class in _HOOK_MARKERS:
            count = text.count("%s START" % marker)
            for _ in range(max(count, 0)):
                res.records.append(
                    AutomationRecord(
                        kind="git-hook",
                        label_class=label_class,
                        cadence_class="event-driven",
                        scope_class="user-session",
                        domain_class="local-cli",
                    )
                )
        if not any(("%s START" % m) in text for m, _ in _HOOK_MARKERS):
            res.records.append(
                AutomationRecord(
                    kind="git-hook",
                    label_class="unknown",
                    cadence_class="event-driven",
                    scope_class="user-session",
                    domain_class="local-cli",
                )
            )
    return res


def enumerate_repo_jobs(repo: Path) -> EnumResult:
    """Repo job records: name (allowlisted or hashed), status, cadence, purpose."""
    res = EnumResult()
    jobs_dir = Path(repo) / ".agents" / "jobs"
    if not jobs_dir.is_dir():
        res.sentinels.append("repo-jobs=absent")
        return res
    for f in sorted(jobs_dir.glob("*.md")):
        if f.name.startswith("_") or f.name == "llms.txt":
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            res.sentinels.append("repo-jobs=unreadable")
            continue
        meta = _frontmatter(text)
        name = meta.get("name") or f.stem
        status = meta.get("status", "").strip().lower()
        if status not in STATUSES:
            status = "unknown"
        cadence_raw = meta.get("cadence", "")
        purpose_raw = meta.get("purpose", "")
        safe = _safe_record_name(name)
        res.jobs.append(
            JobRecord(
                record=safe if safe else _hash_record_name(name),
                status=status,
                cadence_class=_job_cadence(cadence_raw),
                purpose_class=classify_purpose(name, purpose_raw),
            )
        )
    return res


_PROSE_CADENCE: Tuple[Tuple[str, str], ...] = (
    ("every second", "sub-minute"),
    ("per minute", "sub-minute"),
    ("minute", "minutes"),
    ("hour", "hourly"),
    ("daily", "daily"),
    ("every day", "daily"),
    ("twice", "twice-daily"),
    ("week", "weekly"),
    ("month", "weekly"),
    ("boot", "boot"),
    ("awake", "always-on"),
    ("continuous", "always-on"),
)


def _job_cadence(cadence_raw: str) -> str:
    c = (cadence_raw or "").strip().lower()
    if not c:
        return "unknown"
    if c == "manual" or c.startswith("manual"):
        return "manual"
    if "*" in c or re.match(r"^[\d*,/\s-]+$", c):
        return bucket_cron_expr(c)
    iv = _interval_seconds(c.split(",")[0].strip())
    if iv is not None:
        return bucket_seconds(iv)
    for needle, cls in _PROSE_CADENCE:
        if needle in c:
            return cls
    return "unknown"


def _frontmatter(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    lines = text.replace("\r\n", "\n").splitlines()
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        val = val.strip().strip('"').strip("'")
        if val in (">", "|", ">-", "|-", ""):
            val = ""  # folded/block scalar: read the next indented line
            continue
        out[key.strip().lower()] = val
    # Second pass: a key whose value was a folded marker takes the next indented line.
    for idx, line in enumerate(lines[1:]):
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        k = key.strip().lower()
        if k and k not in out:
            nxt = lines[1:][idx + 1] if idx + 1 < len(lines[1:]) else ""
            if nxt.startswith((" ", "\t")) and nxt.strip():
                out[k] = nxt.strip().strip('"').strip("'")
    return out


def collect_all(
    repo: Optional[Path] = None,
    plist_dirs: Optional[Sequence[Path]] = None,
    hermes_jobs: Optional[Path] = None,
    include_repo_jobs: bool = True,
) -> EnumResult:
    """Collect every source. Sources that cannot be read become sentinels."""
    merged = EnumResult()
    if plist_dirs is None:
        home = Path.home()
        plist_dirs = [
            home / "Library" / "LaunchAgents",
            Path("/Library/LaunchAgents"),
            Path("/Library/LaunchDaemons"),
        ]
    if hermes_jobs is None:
        hermes_jobs = Path.home() / ".hermes" / "cron" / "jobs.json"

    for part in (enumerate_launchd(plist_dirs), enumerate_hermes_jobs(hermes_jobs), enumerate_user_cron()):
        merged.records.extend(part.records)
        merged.sentinels.extend(part.sentinels)

    if repo is not None:
        hooks = enumerate_git_hooks(repo)
        merged.records.extend(hooks.records)
        merged.sentinels.extend(hooks.sentinels)
        if include_repo_jobs:
            jobs = enumerate_repo_jobs(repo)
            merged.jobs.extend(jobs.jobs)
            merged.sentinels.extend(jobs.sentinels)

    # Deterministic order regardless of filesystem iteration order. Do NOT set()-dedup
    # records/jobs: identical class rows are how `n=` counts stay honest. Sentinels are
    # deduped because a repeated source name carries no extra information.
    merged.records = sorted(merged.records, key=lambda r: r.key())
    merged.jobs = sorted(merged.jobs, key=lambda j: j.key())
    merged.sentinels = sorted(set(merged.sentinels))
    return merged


# --------------------------------------------------------------------------- #
# Emission. The ONLY place tokens become text.
# --------------------------------------------------------------------------- #


def emit_automation_lines(records: Iterable[AutomationRecord]) -> List[str]:
    """Aggregate by class tuple so identical rows carry a count and merge stably."""
    tally: Dict[Tuple[str, str, str, str, str], int] = {}
    for rec in records:
        tally[rec.key()] = tally.get(rec.key(), 0) + 1
    lines: List[str] = []
    for key in sorted(tally):
        kind, label_class, cadence_class, scope_class, domain_class = key
        lines.append(
            "- jobs: kind=%s label-class=%s cadence-class=%s scope-class=%s domain-class=%s n=%d"
            % (kind, label_class, cadence_class, scope_class, domain_class, tally[key])
        )
    return lines


def emit_jobs_lines(jobs: Iterable[JobRecord]) -> List[str]:
    lines: List[str] = []
    for job in sorted(set(jobs), key=lambda j: j.key()):
        lines.append(
            "- jobs: record=%s status=%s cadence-class=%s purpose-class=%s"
            % (job.record, job.status, job.cadence_class, job.purpose_class)
        )
    return lines


def emit_sentinel_lines(sentinels: Iterable[str]) -> List[str]:
    """Sentinels are the honesty contract: unenumerable sources are named, not omitted."""
    out: List[str] = []
    for s in sorted(set(sentinels)):
        # Sentinels are built from fixed vocabulary + fixed source names; re-validate
        # so a stray source name cannot smuggle free text into the ledger.
        if not re.match(r"^[a-z0-9][a-z0-9._-]{0,40}=[a-z0-9-]{1,20}$", s):
            s = "source=unknown"
        out.append("- jobs: %s" % s)
    return out


# --------------------------------------------------------------------------- #
# Grammar. Single source of truth for BOTH send and receive. A line that fails
# here is dropped entirely — never truncated to fit, never "best effort".
# --------------------------------------------------------------------------- #

JOBS_LINE_RE = re.compile(r"^- jobs: ([a-z0-9][a-z0-9-]{0,20}=[a-z0-9._-]{1,40}(?: [a-z0-9][a-z0-9-]{0,20}=[a-z0-9._-]{1,40})*)$")

_AUTOMATION_KEYS = ("kind", "label-class", "cadence-class", "scope-class", "domain-class", "n")
_JOB_KEYS = ("record", "status", "cadence-class", "purpose-class")
_SENTINEL_KEYS = ("launchd", "internal-cron", "user-cron", "root-cron", "git-hooks", "repo-jobs", "source")

_VOCAB: Dict[str, Tuple[str, ...]] = {
    "kind": KINDS,
    "label-class": LABEL_CLASSES,
    "cadence-class": CADENCE_BUCKETS,
    "scope-class": SCOPE_CLASSES,
    "domain-class": DOMAIN_CLASSES,
    "purpose-class": PURPOSE_CLASSES,
    "status": STATUSES,
}


def validate_jobs_line(line: str) -> bool:
    """True only if `line` is exactly one permitted shape with in-vocabulary values."""
    if not isinstance(line, str):
        return False
    s = line.strip()
    m = JOBS_LINE_RE.match(s)
    if not m:
        return False
    pairs: Dict[str, str] = {}
    for token in m.group(1).split():
        key, _, val = token.partition("=")
        if not val or key in pairs:
            return False  # duplicate or empty key is malformed
        pairs[key] = val

    keys = set(pairs)

    # Shape A: automation census row.
    if keys == set(_AUTOMATION_KEYS):
        if not pairs["n"].isdigit() or int(pairs["n"]) < 1 or int(pairs["n"]) > 10000:
            return False
        return all(pairs[k] in _VOCAB[k] for k in _AUTOMATION_KEYS if k != "n")

    # Shape B: repo job row. `record` must be a SAFE name (same gate as emission) or a
    # hash; an open charset here once let a secret-shaped token through verbatim.
    if keys == set(_JOB_KEYS):
        record = pairs["record"]
        if not (is_safe_record_name(record) or re.match(r"^job-[0-9a-f]{6}$", record)):
            return False
        return all(pairs[k] in _VOCAB[k] for k in _JOB_KEYS if k != "record")

    # Shape C: source sentinel. State must be from the closed enum.
    if len(keys) == 1:
        key = next(iter(keys))
        return key in _SENTINEL_KEYS and pairs[key] in SENTINEL_STATES

    return False


# --------------------------------------------------------------------------- #
# Snapshot entry point
# --------------------------------------------------------------------------- #


def snapshot_automations(
    repo: Optional[Path] = None,
    plist_dirs: Optional[Sequence[Path]] = None,
    hermes_jobs: Optional[Path] = None,
    include_repo_jobs: bool = True,
) -> List[str]:
    """Return the ledger-ready `- jobs:` block. Every line is grammar-valid.

    This is the last gate before text reaches `src/federation_pqc.py`: if a line
    fails `validate_jobs_line` the whole snapshot raises rather than emit it.
    """
    res = collect_all(repo, plist_dirs, hermes_jobs, include_repo_jobs)
    lines = emit_automation_lines(res.records)
    lines += emit_jobs_lines(res.jobs)
    lines += emit_sentinel_lines(res.sentinels)
    bad = [ln for ln in lines if not validate_jobs_line(ln)]
    if bad:
        raise ValueError("automation_enum emitted invalid line(s): %r" % bad[:3])
    return lines


# --------------------------------------------------------------------------- #
# Tier-1 LOCAL inventory — full detail, never transmitted.
#
# The operator's inventory (labels, argv, paths, ports) is useful, so it is kept.
# It is kept OUTSIDE every repository on purpose: `machine_sync.sh` snapshots
# working trees with `git add -A`, so a repo-local file would ride a bundle to a
# peer through a path that never touches the federation scrubber. Written 0600 in
# a 0700 dir. This function is the only writer of a file; `snapshot_automations`
# is the only writer of the ledger, and they never share a destination.
# --------------------------------------------------------------------------- #

_LOCAL_DIR_MODE = 0o700
_LOCAL_FILE_MODE = 0o600


def local_inventory_path() -> Path:
    """`~/.config/ainish-coder/automations.local.json`, honouring AINISH_CONFIG_DIR."""
    base = os.environ.get("AINISH_CONFIG_DIR") or str(Path.home() / ".config" / "ainish-coder")
    return Path(base) / "automations.local.json"


def _local_launchd(plist_dirs: Sequence[Path]) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    for raw in plist_dirs:
        d = Path(raw)
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.plist")):
            if f.name.endswith(".bak") or ".bak-" in f.name:
                continue
            try:
                with open(f, "rb") as fh:
                    plist = plistlib.load(fh)
            except Exception:
                continue
            if not isinstance(plist, dict):
                continue
            keepalive = plist.get("KeepAlive")
            if isinstance(keepalive, dict):
                keepalive = keepalive.get("KeepAlive", False)
            out.append(
                {
                    "kind": "launchd",
                    "label": str(plist.get("Label") or f.stem),
                    "program": str(plist.get("Program") or ""),
                    "args": [str(a) for a in (plist.get("ProgramArguments") or [])],
                    "start_interval": plist.get("StartInterval"),
                    "keepalive": bool(keepalive),
                    "run_at_load": bool(plist.get("RunAtLoad")),
                    "cadence_class": _plist_timing(plist),
                    "source_dir": str(d),
                }
            )
    return out


def _local_repo_jobs(repo: Optional[Path]) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    if repo is None:
        return out
    jobs_dir = Path(repo) / ".agents" / "jobs"
    if not jobs_dir.is_dir():
        return out
    for f in sorted(jobs_dir.glob("*.md")):
        if f.name.startswith("_") or f.name == "llms.txt":
            continue
        try:
            meta = _frontmatter(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        out.append({"kind": "repo-job", "file": f.name, **{k: meta.get(k, "") for k in (
            "name", "status", "harness", "profile", "cadence", "tooling", "purpose", "owner")}})
    return out


# Operational fields only. `prompt`, `last_failure`, `origin` (chat/user ids) and
# `last_dispatch` are deliberately dropped: a failure log naming a remote and a chat id
# is not an automation inventory, and least-collection applies even to a 0600 local file.
_HERMES_LOCAL_FIELDS: Tuple[str, ...] = (
    "name", "id", "enabled", "state", "schedule_display", "script", "skill", "deliver",
    "last_status", "last_run_at", "next_run_at", "workdir", "no_agent", "provider",
)


def collect_local_inventory(
    repo: Optional[Path] = None,
    plist_dirs: Optional[Sequence[Path]] = None,
    hermes_jobs: Optional[Path] = None,
) -> Dict[str, object]:
    """Full-detail inventory for the operator alone. NOT for the ledger."""
    home = Path.home()
    if plist_dirs is None:
        plist_dirs = [home / "Library" / "LaunchAgents", Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons")]
    else:
        plist_dirs = [Path(x) for x in plist_dirs]
    try:
        cron = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
        cron_lines = [ln for ln in cron.stdout.splitlines() if ln.strip() and not ln.strip().startswith("#")] if cron.returncode == 0 else []
    except Exception:
        cron_lines = []
    hj_path = Path(hermes_jobs) if hermes_jobs else (home / ".hermes" / "cron" / "jobs.json")
    hermes_rows: List[object] = []
    if hj_path.is_file():
        try:
            data = json.loads(hj_path.read_text(encoding="utf-8", errors="replace"))
            items = data.get("jobs") if isinstance(data, dict) else data
            for item in (items if isinstance(items, list) else []):
                if not isinstance(item, dict):
                    continue
                row = {k: item[k] for k in _HERMES_LOCAL_FIELDS if k in item}
                sched = item.get("schedule")
                if isinstance(sched, dict):
                    row["schedule_expr"] = sched.get("expr")
                hermes_rows.append(row)
        except Exception:
            hermes_rows = []
    return {
        "format": "ainish-coder/automations-local/v1",
        "machine": os.uname().nodename,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "access": "local-only; never transmitted; outside every repository",
        "launchd": _local_launchd(plist_dirs),
        "user_cron": cron_lines,
        "hermes_jobs": hermes_rows,
        "repo_jobs": _local_repo_jobs(repo),
        "unenumerable": ["root-cron (needs sudo)"],
    }


def write_local_inventory(
    repo: Optional[Path] = None,
    path: Optional[Path] = None,
    plist_dirs: Optional[Sequence[Path]] = None,
    hermes_jobs: Optional[Path] = None,
) -> Dict[str, object]:
    """Write the full inventory 0600 into a 0700 dir. Returns a summary, never the content."""
    dest = Path(path) if path else local_inventory_path()
    dest.parent.mkdir(parents=True, exist_ok=True, mode=_LOCAL_DIR_MODE)
    try:
        os.chmod(dest.parent, _LOCAL_DIR_MODE)
    except OSError:
        pass
    doc = collect_local_inventory(repo, plist_dirs=plist_dirs, hermes_jobs=hermes_jobs)
    fd = os.open(str(dest), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, _LOCAL_FILE_MODE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=2, sort_keys=True)
            fh.write("\n")
    finally:
        pass
    os.chmod(dest, _LOCAL_FILE_MODE)
    return {
        "ok": True,
        "path": str(dest),
        "mode": oct(_LOCAL_FILE_MODE),
        "launchd": len(doc["launchd"]),
        "user_cron": len(doc["user_cron"]),
        "hermes_jobs": len(doc["hermes_jobs"]),
        "repo_jobs": len(doc["repo_jobs"]),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Deterministic automation enumeration for the federation ledger")
    ap.add_argument("--repo", default=None)
    ap.add_argument("--ledger", action="store_true", help="Print the enum-only ledger block")
    ap.add_argument("--local", action="store_true", help="Write the full local inventory (never transmitted)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.local:
        res = write_local_inventory(Path(args.repo) if args.repo else None)
        print(json.dumps(res, sort_keys=True) if args.json else "wrote %s (%d launchd, %d cron, %d hermes, %d repo jobs, mode %s)" % (
            res["path"], res["launchd"], res["user_cron"], res["hermes_jobs"], res["repo_jobs"], res["mode"]))
        return 0

    lines = snapshot_automations(repo=Path(args.repo) if args.repo else None)
    if args.json:
        print(json.dumps({"count": len(lines), "lines": lines}, indent=2))
    else:
        for ln in lines:
            print(ln)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


_vocab_check()
