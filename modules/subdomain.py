#!/usr/bin/env python3
"""
Subdomain Module - Hardened Version
- Preflight checks (DNS, tool availability) before doing any work
- Parallel passive source execution
- Fixed massdns resolver format bug
- Fixed dedup bug (no more hyphen-collision merges)
- Retry/backoff on HTTP calls, graceful degradation on network failure
- Embedded fallback wordlist if download + local paths all fail
"""

import json
import os
import re
import subprocess
import shutil
import signal
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Set, List, Optional, Dict, Callable, TypeVar
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter, Retry

VALID_HOST_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*$")
T = TypeVar("T")

# ---------- COLORS ----------
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BOLD = '\033[1m'
    DIM = '\033[2m'
    RESET = '\033[0m'


class Console:
    @staticmethod
    def info(msg): print(f"{Colors.CYAN}[*]{Colors.RESET} {msg}")
    @staticmethod
    def success(msg): print(f"{Colors.GREEN}[✓]{Colors.RESET} {msg}")
    @staticmethod
    def warning(msg): print(f"{Colors.YELLOW}[!]{Colors.RESET} {msg}")
    @staticmethod
    def error(msg): print(f"{Colors.RED}[✗]{Colors.RESET} {msg}")
    @staticmethod
    def header(msg): print(f"\n{Colors.BOLD}{Colors.HEADER}▶ {msg}{Colors.RESET}")
    @staticmethod
    def subheader(msg): print(f"  {Colors.BOLD}{Colors.BLUE}→{Colors.RESET} {msg}")
    @staticmethod
    def result(msg): print(f"    {Colors.GREEN}✔{Colors.RESET} {msg}")
    @staticmethod
    def fail(msg): print(f"    {Colors.RED}✘{Colors.RESET} {msg}")
    @staticmethod
    def dim(msg): print(f"  {Colors.DIM}{msg}{Colors.RESET}")
    @staticmethod
    def separator(): print(Colors.DIM + "─" * 60 + Colors.RESET)

    @staticmethod
    def ask_yes_no(prompt: str, default: bool = True) -> bool:
        """y/n prompt. Ctrl+C/EOF (e.g. piped input) falls back to default
        instead of crashing."""
        suffix = "[Y/n]" if default else "[y/N]"
        try:
            resp = input(f"{Colors.YELLOW}[?]{Colors.RESET} {prompt} {suffix} ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        if not resp:
            return default
        return resp.startswith("y")

    @staticmethod
    def ask_retry(prompt: str) -> bool:
        """Returns True to retry, False to skip. Same EOF/Ctrl+C safety as ask_yes_no."""
        try:
            resp = input(f"{Colors.YELLOW}[?]{Colors.RESET} {prompt} [r]etry / [s]kip (default: skip) ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        return resp.startswith("r")


# A small last-resort wordlist so brute-force never fully dies just
# because GitHub/raw.githubusercontent.com is unreachable. Not a
# replacement for a real wordlist - just keeps the module functional.
FALLBACK_WORDLIST = [
    "www", "api", "dev", "staging", "stage", "test", "admin", "portal",
    "app", "mail", "smtp", "ftp", "vpn", "cdn", "static", "beta",
    "prod", "internal", "dashboard", "auth", "login", "docs", "status",
    "monitor", "grafana", "jenkins", "gitlab", "git", "ci", "cd",
    "assets", "media", "images", "img", "s3", "storage", "db",
    "api-docs", "graphql", "ws", "websocket", "chat", "support",
    "help", "blog", "shop", "store", "payments", "billing", "secure",
    "sso", "oauth", "id", "accounts", "console", "panel", "cpanel",
    "webmail", "ns1", "ns2", "mx", "m", "mobile", "old", "new",
    "demo", "sandbox", "uat", "qa", "preprod", "release", "v1", "v2",
]

# Known-good public DNS resolvers for massdns (plain IP per line format,
# NOT /etc/resolv.conf's "nameserver X" syntax).
PUBLIC_RESOLVERS = [
    "1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "208.67.222.222",
]

# Real install commands per tool. Run with shell=True since these are fixed,
# hardcoded, trusted command strings (no user input interpolated) - not a
# shell-injection risk. Output is NOT captured so sudo password prompts and
# go/git progress show live in the user's terminal.
INSTALL_COMMANDS = {
    "subfinder": "go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest",
    "assetfinder": "go install github.com/tomnomnom/assetfinder@latest",
    "httpx": "go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest",
    "amass": "sudo apt install -y amass",
    "massdns": (
        "cd /tmp && rm -rf massdns && git clone --depth 1 "
        "https://github.com/blechschmidt/massdns && cd massdns && make && "
        "sudo cp bin/massdns /usr/local/bin/massdns"
    ),
}
# subfinder/assetfinder/httpx need Go's toolchain; without it the install
# command above will just fail with "go: command not found".
GO_REQUIRED = {"subfinder", "assetfinder", "httpx"}


def make_retrying_session(retries: int = 3, backoff: float = 1.0) -> requests.Session:
    """Session with retry/backoff so a single flaky request doesn't kill a whole phase.
    429 is deliberately NOT in the retry list - retrying a rate-limited endpoint
    just burns time for the same result, so we detect and report 429 immediately
    and move on instead."""
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (recon-framework)"})
    retry_cfg = Retry(
        total=retries,
        backoff_factor=backoff,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry_cfg)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def normalize_host(host: str, target: str) -> Optional[str]:
    """Lowercase, strip wildcards/scheme/trailing dots, and validate that
    the result is actually a well-formed hostname under the target. Returns
    None for garbage entries (empty strings, IPs, malformed names, or
    hosts that don't actually belong to the target) so junk never makes
    it into the subdomain set."""
    if not host:
        return None
    host = host.strip().lower()
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/")[0].split(":")[0]  # strip path/port
    host = host.lstrip("*.").rstrip(".")
    if not host or not host.endswith(target):
        return None
    if not VALID_HOST_RE.match(host):
        return None
    return host


def find_go_bin_dir() -> Optional[Path]:
    """Go installs binaries to $GOBIN or $GOPATH/bin or ~/go/bin, which may
    not be on PATH yet in this process even right after a successful
    'go install'. Check the common locations so we can still find and use
    the tool for the rest of this run."""
    for env_var in ("GOBIN", "GOPATH"):
        val = os.environ.get(env_var)
        if val:
            candidate = Path(val) if env_var == "GOBIN" else Path(val) / "bin"
            if candidate.is_dir():
                return candidate
    default = Path.home() / "go" / "bin"
    return default if default.is_dir() else None


class Retryable:
    """Wraps a zero-arg callable and, on failure, offers the user a retry
    or skip prompt (when interactive) instead of just logging an error and
    moving on. Used for every external tool call and HTTP source so 'timed
    out'-style failures are recoverable in one keypress instead of forcing
    a whole re-run."""

    def __init__(self, interactive: bool):
        self.interactive = interactive

    def run(self, name: str, fn: Callable[[], T], on_error_msg: Callable[[Exception], str]) -> Optional[T]:
        while True:
            try:
                return fn()
            except Exception as e:  # noqa: BLE001 - deliberately broad, converted to a clean message below
                msg = on_error_msg(e)
                Console.fail(f"{name} error: {msg}")
                if self.interactive and Console.ask_retry(f"Retry {name}?"):
                    Console.dim(f"Retrying {name}...")
                    continue
                return None


class SubdomainModule:
    def __init__(self, config: dict, target: str, output_dir: Path):
        self.config = config
        self.target = target
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.subdomains: Set[str] = set()
        self.live_hosts: Set[str] = set()
        self.session = make_retrying_session()

        # Interactive mode: prompt to install missing tools / retry failed
        # ones. Auto-detected off when stdin isn't a real terminal (cron,
        # CI, piped input) so the script never hangs waiting for input
        # nobody can answer. Overridable via config for explicit control.
        auto_detect_interactive = sys.stdin.isatty() and sys.stdout.isatty()
        self.interactive: bool = config.get("interactive", auto_detect_interactive)
        self.auto_yes: bool = config.get("auto_yes", False)
        self.retry = Retryable(interactive=self.interactive)

        # Populated during preflight, used to decide what to skip/warn about
        self.dns_ok: bool = False
        self.available_tools: Dict[str, bool] = {}

    # ----------------------------------------------------------------------
    # PREFLIGHT
    # ----------------------------------------------------------------------
    def _preflight(self) -> None:
        Console.subheader("Preflight checks")

        # DNS / internet reachability check - fail fast with ONE clear
        # message instead of 4 separate cryptic tracebacks later.
        self.dns_ok = self._check_dns()
        if self.dns_ok:
            Console.result("DNS resolution: OK")
        else:
            Console.fail("DNS resolution: FAILED")
            Console.warning(
                "No internet/DNS from this host. If you're in a VirtualBox VM, "
                "check: NAT DNS proxy is enabled, /etc/resolv.conf has a valid "
                "nameserver (try 'echo nameserver 1.1.1.1 | sudo tee /etc/resolv.conf'), "
                "and no VPN/Burp interface is capturing DNS traffic. "
                "Passive sources, CT logs, and wordlist download will be skipped."
            )

        # Tool availability - check once up front, report clearly what's
        # missing. If interactive, offer to install right now instead of
        # just printing a hint the user has to copy-paste later.
        tool_names = ["subfinder", "assetfinder", "amass", "massdns", "httpx", "httpx-toolkit"]
        for tool in tool_names:
            found = shutil.which(tool) is not None
            self.available_tools[tool] = found
            if found:
                Console.result(f"{tool}: found")
            elif tool == "httpx-toolkit":
                continue  # alt name for httpx, only relevant if httpx itself is also missing
            else:
                Console.warning(f"{tool}: not found")
                if self._offer_install(tool):
                    self.available_tools[tool] = shutil.which(tool) is not None

        if not (self.available_tools.get("httpx") or self.available_tools.get("httpx-toolkit")):
            Console.error("Neither httpx nor httpx-toolkit is installed - live host checking will be skipped entirely.")

    def _offer_install(self, tool: str) -> bool:
        """Offers to install a missing tool right now. Returns True if an
        install was attempted (regardless of success/failure), so the
        caller knows to re-check availability."""
        install_cmd = INSTALL_COMMANDS.get(tool)
        if not install_cmd:
            return False

        if tool in GO_REQUIRED and not shutil.which("go"):
            Console.dim(f"  (needs Go toolchain first: sudo apt install -y golang-go)")
            return False

        if not self.auto_yes and not self.interactive:
            Console.dim(f"  Install manually: {install_cmd}")
            return False  # non-interactive run with no auto-yes: skip silently, hint given above

        do_install = self.auto_yes or Console.ask_yes_no(f"Install {tool} now?", default=True)
        if not do_install:
            Console.dim(f"  Skipping {tool} for this run  ->  {install_cmd}")
            return False

        Console.info(f"Installing {tool}...")
        try:
            result = subprocess.run(install_cmd, shell=True, timeout=300)
            success = result.returncode == 0
        except subprocess.TimeoutExpired:
            Console.fail(f"{tool} install timed out")
            return True
        except OSError as e:
            Console.fail(f"{tool} install failed to start: {e}")
            return True

        if success and shutil.which(tool):
            Console.success(f"{tool} installed")
        elif success:
            # Command exited 0 but binary still isn't on PATH - almost
            # always a Go tool that landed in ~/go/bin, which isn't in
            # PATH yet for this shell session.
            go_bin = find_go_bin_dir()
            if go_bin and (go_bin / tool).exists():
                os.environ["PATH"] = f"{go_bin}{os.pathsep}{os.environ.get('PATH', '')}"
                Console.success(f"{tool} installed to {go_bin} (added to PATH for this run)")
                Console.dim(f"  Add 'export PATH=\"{go_bin}:$PATH\"' to your ~/.zshrc/~/.bashrc to keep it available")
            else:
                Console.fail(f"{tool} install command succeeded but binary still not found on PATH")
        else:
            Console.fail(f"{tool} install command exited with an error (see output above)")

        return True

    @staticmethod
    def _check_dns(host: str = "one.one.one.one", timeout: float = 3.0) -> bool:
        try:
            socket.setdefaulttimeout(timeout)
            socket.gethostbyname(host)
            return True
        except OSError:
            return False

    # ----------------------------------------------------------------------
    # MAIN
    # ----------------------------------------------------------------------
    def run(self) -> List[str]:
        Console.header(f"Subdomain Enumeration for {self.target}")
        Console.separator()
        started_at = datetime.now()

        try:
            return self._run_impl(started_at)
        except KeyboardInterrupt:
            Console.separator()
            Console.warning("Interrupted - saving partial results before exit...")
            self._save_final_outputs()
            Console.info(f"  Partial results: {len(self.subdomains)} subdomains, {len(self.live_hosts)} live hosts")
            return sorted(self.live_hosts)

    def _run_impl(self, started_at: datetime) -> List[str]:
        self._preflight()
        Console.separator()

        self._load_subdomains()
        self._passive_sources()

        if self.dns_ok:
            self._ct_logs()
        else:
            Console.subheader("CT logs")
            Console.dim("Skipped (no DNS/internet)")

        self._bruteforce()
        self._deduplicate()
        self._check_live_hosts()
        self._categorize_and_save()

        final_file = self._save_final_outputs()
        elapsed = (datetime.now() - started_at).total_seconds()

        Console.separator()
        Console.success("FINAL RESULTS")
        Console.info(f"  Total unique subdomains: {len(self.subdomains)}")
        Console.info(f"  Live hosts: {len(self.live_hosts)}")
        Console.info(f"  Time elapsed: {elapsed:.1f}s")
        Console.info(f"  Results saved to: {final_file}")
        if not self.dns_ok:
            Console.warning("  Note: DNS was unavailable, so passive/CT/download sources were skipped or degraded.")
        Console.separator()

        live_list = sorted(self.live_hosts)

        if self.live_hosts:
            Console.success(f"Found {len(self.live_hosts)} live hosts:")
            for host in sorted(self.live_hosts)[:30]:
                print(f"    {Colors.GREEN}•{Colors.RESET} {host}")
            if len(self.live_hosts) > 30:
                Console.dim(f"    ... and {len(self.live_hosts) - 30} more")
        else:
            Console.error("NO LIVE HOSTS FOUND!")
            if self.subdomains and not (self.available_tools.get("httpx") or self.available_tools.get("httpx-toolkit")):
                Console.dim(f"  ({len(self.subdomains)} subdomains were found but httpx isn't installed to probe them)")

        return live_list

    def _save_final_outputs(self) -> Path:
        """Writes the plain-text live-hosts file plus a JSON summary. The
        JSON is the handoff point for other modules in your framework
        (port scanning, screenshotting, etc.) so they don't have to re-parse
        text output."""
        final_file = self.output_dir / "final_live_subdomains.txt"
        try:
            final_file.write_text("\n".join(sorted(self.live_hosts)))
        except OSError as e:
            Console.error(f"Could not write final file: {e}")

        try:
            summary = {
                "target": self.target,
                "generated_at": datetime.now().isoformat(),
                "dns_ok": self.dns_ok,
                "tools_available": self.available_tools,
                "total_subdomains": len(self.subdomains),
                "total_live_hosts": len(self.live_hosts),
                "subdomains": sorted(self.subdomains),
                "live_hosts": sorted(self.live_hosts),
            }
            (self.output_dir / "summary.json").write_text(json.dumps(summary, indent=2))
        except OSError as e:
            Console.fail(f"Could not write summary.json: {e}")

        return final_file

    # ----------------------------------------------------------------------
    # 1. LOAD SUBDOMAINS
    # ----------------------------------------------------------------------
    def _load_subdomains(self):
        file_locations = [
            Path(f"{self.target}.txt"),
            Path.home() / f"{self.target}.txt",
            Path.home() / "recon-framework" / f"{self.target}.txt",
            self.output_dir / f"{self.target}.txt",
        ]

        for file_path in file_locations:
            if file_path.exists():
                Console.subheader("Loading subdomains")
                try:
                    raw = [line.strip() for line in file_path.read_text().splitlines() if line.strip()]
                    domains = {normalize_host(d, self.target) for d in raw}
                    domains.discard(None)
                    self.subdomains.update(domains)
                    skipped = len(raw) - len(domains)
                    msg = f"Loaded {len(domains)} subdomains from {file_path.name}"
                    if skipped:
                        msg += f" ({skipped} invalid/unrelated lines skipped)"
                    Console.result(msg)
                except OSError as e:
                    Console.fail(f"Could not read {file_path}: {e}")
                return
        # No pre-existing subdomain file - this is the normal case for a
        # fresh target, so we skip it silently instead of printing a
        # phase header + warning for something that isn't an error.

    # ----------------------------------------------------------------------
    # 2. PASSIVE SOURCES (run in parallel)
    # ----------------------------------------------------------------------
    def _run_cli_tool(self, cmd: List[str], timeout: int) -> List[str]:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if result.returncode != 0 and not result.stdout:
                raise RuntimeError(result.stderr.strip()[:200] or f"exit code {result.returncode}")
            return [d.strip() for d in result.stdout.split("\n") if d.strip()]
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"timed out after {timeout}s")

    def _passive_sources(self):
        Console.subheader("Passive sources")

        jobs: Dict[str, tuple] = {}
        if self.available_tools.get("subfinder"):
            jobs["subfinder"] = (["subfinder", "-d", self.target, "-silent"], 120)
        if self.available_tools.get("assetfinder"):
            jobs["assetfinder"] = (["assetfinder", "--subs-only", self.target], 60)
        if self.available_tools.get("amass") and self.dns_ok:
            # Passing our own trusted resolvers avoids amass's "unable to
            # build the pool of untrusted resolvers" error - that happens
            # when amass tries to fetch and validate a public resolver list
            # over the network itself and the probe fails (common in VM/NAT
            # setups). Supplying known-good resolvers skips that step.
            jobs["amass"] = (
                ["amass", "enum", "-passive", "-d", self.target, "-r", ",".join(PUBLIC_RESOLVERS)],
                180,
            )
        elif self.available_tools.get("amass") and not self.dns_ok:
            Console.dim("amass skipped (no DNS/internet)")

        if not jobs:
            Console.dim("No passive enumeration tools available")
            return

        Console.dim(f"Running {', '.join(jobs.keys())} in parallel...")
        failed: Dict[str, tuple] = {}
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futures = {pool.submit(self._run_cli_tool, cmd, timeout): name for name, (cmd, timeout) in jobs.items()}
            for future in as_completed(futures):
                name = futures[future]
                try:
                    raw = future.result()
                    domains = {normalize_host(d, self.target) for d in raw}
                    domains.discard(None)
                    self.subdomains.update(domains)
                    Console.result(f"{name.capitalize()}: {len(domains)} found")
                except RuntimeError as e:
                    Console.fail(f"{name.capitalize()} error: {e}")
                    failed[name] = jobs[name]

        # Retries happen serially, one at a time, after the parallel batch -
        # asking for input mid-ThreadPoolExecutor would interleave prompts
        # from multiple threads and be unreadable.
        for name, (cmd, timeout) in failed.items():
            if not self.interactive:
                continue
            if not Console.ask_retry(f"{name.capitalize()} failed."):
                continue
            # Give it more room on retry in case it was a marginal timeout.
            retry_timeout = timeout * 2
            Console.dim(f"Retrying {name} (timeout raised to {retry_timeout}s)...")
            try:
                raw = self._run_cli_tool(cmd, retry_timeout)
                domains = {normalize_host(d, self.target) for d in raw}
                domains.discard(None)
                self.subdomains.update(domains)
                Console.result(f"{name.capitalize()}: {len(domains)} found")
            except RuntimeError as e:
                Console.fail(f"{name.capitalize()} error: {e} (giving up)")

    # ----------------------------------------------------------------------
    # 3. CT LOGS
    # ----------------------------------------------------------------------
    def _ct_logs(self):
        Console.subheader("CT logs / passive DNS")

        # Each of these free APIs is individually flaky (rate limits, moved
        # domains, 502s). Running several means one or two failing still
        # leaves you with data instead of the whole phase producing zero.
        # Anubis (jldc.me) was dropped - it now redirects to a domain that
        # blocks requests, so it never succeeds and was pure error noise.
        sources = {
            "crt.sh": (
                f"https://crt.sh/?q=%25.{self.target}&output=json",
                lambda data: {n for e in data for n in e.get("name_value", "").split("\n")},
            ),
            "AlienVault": (
                f"https://otx.alienvault.com/api/v1/indicators/domain/{self.target}/passive_dns",
                lambda data: {e.get("hostname", "") for e in data.get("passive_dns", [])},
            ),
            "CertSpotter": (
                f"https://api.certspotter.com/v1/issuances?domain={self.target}&include_subdomains=true&expand=dns_names",
                lambda data: {n for e in data for n in e.get("dns_names", [])},
            ),
            "HackerTarget": (
                f"https://api.hackertarget.com/hostsearch/?q={self.target}",
                None,  # plain text, handled separately below
            ),
        }

        for name, (url, extractor) in sources.items():
            while True:
                try:
                    resp = self.session.get(url, timeout=15)
                    resp.raise_for_status()

                    if extractor is None:  # HackerTarget: plain "host,ip" lines
                        if "API count exceeded" in resp.text:
                            raise requests.RequestException("daily quota exceeded")
                        raw = {line.split(",")[0] for line in resp.text.splitlines() if line.strip()}
                    else:
                        raw = extractor(resp.json())

                    domains = {normalize_host(d, self.target) for d in raw}
                    domains.discard(None)
                    self.subdomains.update(domains)
                    Console.result(f"{name}: {len(domains)} found")
                    break
                except requests.HTTPError as e:
                    code = e.response.status_code if e.response is not None else "?"
                    if code == 429:
                        Console.dim(f"{name}: rate-limited by their API, skipped (normal, not a bug)")
                        break  # retrying a rate limit immediately never helps - don't prompt for it
                    Console.fail(f"{name}: HTTP {code}")
                    if self.interactive and Console.ask_retry(f"Retry {name}?"):
                        continue
                    break
                except (requests.RequestException, ValueError, KeyError) as e:
                    Console.fail(f"{name}: unreachable ({type(e).__name__})")
                    if self.interactive and Console.ask_retry(f"Retry {name}?"):
                        continue
                    break

    # ----------------------------------------------------------------------
    # 4. BRUTE-FORCE
    # ----------------------------------------------------------------------
    def _bruteforce(self):
        Console.subheader("Brute-force")

        if not self.available_tools.get("massdns"):
            Console.dim("massdns not installed, skipping brute-force")
            return

        wordlist = self._get_wordlist()
        if not wordlist:
            Console.dim("No wordlist available, skipping brute-force")
            return

        resolvers_file = self._get_resolvers_file()
        if not resolvers_file:
            Console.fail("Could not prepare a resolvers file for massdns, skipping")
            return

        temp_file = f"/tmp/{self.target}_bruteforce.txt"
        try:
            subs = [line.strip() for line in Path(wordlist).read_text().splitlines() if line.strip()]
            Path(temp_file).write_text("\n".join(f"{sub}.{self.target}" for sub in subs))

            while True:
                try:
                    result = subprocess.run(
                        ["massdns", "-r", str(resolvers_file), "-t", "A", "-o", "S", temp_file],
                        capture_output=True, text=True, timeout=300,
                    )
                    break
                except subprocess.TimeoutExpired:
                    Console.fail("Massdns timed out")
                    if self.interactive and Console.ask_retry("Retry massdns?"):
                        continue
                    return

            domains = set()
            for line in result.stdout.split("\n"):
                if " A " in line:
                    d = normalize_host(line.split()[0], self.target)
                    if d:
                        domains.add(d)
            self.subdomains.update(domains)
            Console.result(f"Massdns: {len(domains)} found (from {len(subs)} candidates)")
        except OSError as e:
            Console.fail(f"Massdns error: {e}")
        finally:
            Path(temp_file).unlink(missing_ok=True)

    def _get_resolvers_file(self) -> Optional[Path]:
        """massdns needs plain IPs, one per line - NOT /etc/resolv.conf's
        'nameserver X.X.X.X' syntax. Build a correct one."""
        resolvers_file = self.output_dir / "resolvers.txt"
        try:
            resolvers_file.write_text("\n".join(PUBLIC_RESOLVERS))
            return resolvers_file
        except OSError as e:
            Console.fail(f"Could not write resolvers file: {e}")
            return None

    def _get_wordlist(self) -> Optional[str]:
        candidates = [
            "/usr/share/wordlists/amass/wordlists/subdomains.txt",
            "/usr/share/seclists/Discovery/DNS/subdomains-top1million-5000.txt",
            "/usr/share/wordlists/seclists/Discovery/DNS/subdomains-top1million-5000.txt",
        ]
        for path in candidates:
            if Path(path).exists():
                return path

        target_file = self.output_dir / "subdomains-top1million-5000.txt"
        if target_file.exists():
            return str(target_file)

        if self.dns_ok:
            Console.dim("Downloading wordlist...")
            try:
                url = "https://raw.githubusercontent.com/danielmiessler/SecLists/master/Discovery/DNS/subdomains-top1million-5000.txt"
                resp = self.session.get(url, timeout=60)
                resp.raise_for_status()
                target_file.write_text(resp.text)
                Console.result("Downloaded wordlist")
                return str(target_file)
            except requests.RequestException as e:
                Console.fail(f"Could not download wordlist: {e}")

        # Last resort: embedded fallback list so brute-force isn't fully dead.
        Console.warning("Using small built-in fallback wordlist (not a substitute for a real one)")
        fallback_file = self.output_dir / "fallback_wordlist.txt"
        fallback_file.write_text("\n".join(FALLBACK_WORDLIST))
        return str(fallback_file)

    # ----------------------------------------------------------------------
    # 5. DEDUPLICATE
    # ----------------------------------------------------------------------
    def _deduplicate(self):
        Console.subheader("Deduplication")
        before = len(self.subdomains)
        # Every source already runs through normalize_host() on the way in,
        # so this is a final safety net rather than the primary dedup pass.
        # Case-insensitive only - the old version stripped hyphens before
        # comparing, which silently merged distinct subdomains like
        # "api-v2.target.com" and "apiv2.target.com".
        cleaned = {normalize_host(s, self.target) for s in self.subdomains}
        cleaned.discard(None)
        self.subdomains = cleaned
        after = len(self.subdomains)
        if before != after:
            Console.result(f"Deduplicated: {before} → {after} ({before - after} duplicate/invalid entries removed)")
        else:
            Console.result(f"Deduplicated: {before} → {after} (no duplicates found)")

        try:
            (self.output_dir / "subdomains_dedup.txt").write_text("\n".join(sorted(self.subdomains)))
        except OSError as e:
            Console.fail(f"Could not save: {e}")

    # ----------------------------------------------------------------------
    # 6. CHECK LIVE HOSTS
    # ----------------------------------------------------------------------
    def _check_live_hosts(self):
        Console.subheader("Checking live hosts")

        if not self.subdomains:
            Console.warning("No subdomains to check")
            return

        httpx_cmd = "httpx-toolkit" if self.available_tools.get("httpx-toolkit") else "httpx"
        if not self.available_tools.get(httpx_cmd):
            Console.warning("No httpx found, skipping live host check")
            return

        Console.dim(f"Checking {len(self.subdomains)} subdomains with {httpx_cmd}...")

        temp_file = f"/tmp/{self.target}_httpx.txt"
        Path(temp_file).write_text("\n".join(self.subdomains))

        cmd = [
            httpx_cmd, "-l", temp_file, "-silent",
            "-threads", "50", "-timeout", "15", "-retries", "2",
        ]

        try:
            while True:
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                    break
                except subprocess.TimeoutExpired:
                    Console.fail("httpx timed out")
                    if self.interactive and Console.ask_retry("Retry httpx?"):
                        continue
                    return

            lines = [line.strip() for line in result.stdout.split("\n") if line.strip()]
            Console.dim(f"httpx output: {len(lines)} lines")

            for line in lines:
                host = line.split("://", 1)[1].split("/")[0] if "://" in line else line
                host = host.split(":")[0]  # strip port
                if host.endswith(self.target):
                    self.live_hosts.add(host)

            Console.result(f"Found {len(self.live_hosts)} live hosts")
            (self.output_dir / "live_hosts_full.txt").write_text(result.stdout)

        except OSError as e:
            Console.fail(f"httpx error: {e}")
        finally:
            Path(temp_file).unlink(missing_ok=True)

    # ----------------------------------------------------------------------
    # 7. CATEGORIZE AND SAVE
    # ----------------------------------------------------------------------
    def _categorize_and_save(self):
        if not self.live_hosts:
            Console.dim("No live hosts to categorize")
            return

        Console.subheader("Categorization")
        categories: Dict[str, List[str]] = {
            "admin": [], "api": [], "dev": [], "test": [],
            "stage": [], "prod": [], "cdn": [], "chat": [],
            "platform": [], "mail": [], "static": [], "status": [],
            "v2": [], "www": [], "other": [],
        }

        for host in self.live_hosts:
            host_lower = host.lower()
            for cat in categories:
                if cat != "other" and cat in host_lower:
                    categories[cat].append(host)
                    break
            else:
                categories["other"].append(host)

        try:
            lines = [f"LIVE HOSTS CATEGORIZATION - {self.target}", "=" * 60, ""]
            for cat, hosts in categories.items():
                if hosts:
                    lines += [f"{cat.upper()} ({len(hosts)})", "-" * 40, *sorted(hosts), ""]
            (self.output_dir / "categorized_live.txt").write_text("\n".join(lines))
            Console.result("Categorization saved")
        except OSError as e:
            Console.fail(f"Could not save: {e}")

        Console.dim("Category breakdown:")
        for cat, hosts in categories.items():
            if hosts:
                print(f"    {Colors.GREEN}{cat.capitalize():10}{Colors.RESET}: {len(hosts)}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Subdomain enumeration module")
    parser.add_argument("-d", "--domain", required=True, help="Target domain")
    parser.add_argument("-o", "--output", default=None, help="Output directory")
    parser.add_argument(
        "-y", "--yes", action="store_true",
        help="Auto-install any missing tools without prompting",
    )
    parser.add_argument(
        "--no-interactive", action="store_true",
        help="Never prompt (no install offers, no retry prompts) - for cron/CI use",
    )
    args = parser.parse_args()

    out_dir = Path(args.output) if args.output else Path.cwd() / "output" / args.domain
    config = {"auto_yes": args.yes}
    if args.no_interactive:
        config["interactive"] = False
    module = SubdomainModule(config=config, target=args.domain, output_dir=out_dir)
    module.run()
