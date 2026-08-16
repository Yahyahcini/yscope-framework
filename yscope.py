#!/usr/bin/env python3
"""
Recon Framework - Main Entry Point
"""

import sys
import argparse
import yaml
from pathlib import Path
from datetime import datetime

# Add modules to path
sys.path.insert(0, str(Path(__file__).parent))

# Import the subdomain module directly (no core/ needed)
from modules.subdomain import SubdomainModule

VERSION = "1.0.0"

# ---------- Simple Logger (built-in, no core needed) ----------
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

class Logger:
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
    def separator(): print(Colors.DIM + "─" * 60 + Colors.RESET)

def ensure_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    return path

# ---------- Main Framework ----------
class ReconFramework:
    def __init__(self):
        self.logger = Logger()
        self.config = self.load_config()
        self.target = None
        self.output_dir = None

    def load_config(self):
        config_path = Path(__file__).parent / "config.yaml"
        if config_path.exists():
            with open(config_path) as f:
                return yaml.safe_load(f) or {}
        return {}

    def setup_target(self, target: str):
        self.target = target
        self.output_dir = Path(__file__).parent / "output" / target
        ensure_dir(self.output_dir)
        self.logger.info(f"Target: {target}")
        self.logger.info(f"Output: {self.output_dir}")
        self.logger.info(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        Logger.separator()

    def run_module(self, module_name: str):
        if module_name == "subdomain":
            # Get subdomain config from main config
            subdomain_config = self.config.get("subdomain", {})
            # Merge with main config for backward compatibility
            subdomain_config["wordlists"] = self.config.get("wordlists", {})
            
            module = SubdomainModule(
                config=subdomain_config,
                target=self.target,
                output_dir=self.output_dir
            )
            results = module.run()
            self.logger.success(f"Module complete: {len(results)} live hosts")
        else:
            self.logger.error(f"Unknown module: {module_name}")

    def run_all(self):
        modules = self.config.get("modules", {}).get("enabled", ["subdomain"])
        for module in modules:
            self.run_module(module)

#!/usr/bin/env python3
"""
Recon Framework - Main Entry Point
"""

import sys
import argparse
import yaml
from pathlib import Path
from datetime import datetime

# Add modules to path
sys.path.insert(0, str(Path(__file__).parent))

# Import the subdomain module directly (no core/ needed)
from modules.subdomain import SubdomainModule

VERSION = "1.0.0"

# ---------- Simple Logger (built-in, no core needed) ----------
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

class Logger:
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
    def separator(): print(Colors.DIM + "─" * 60 + Colors.RESET)

def ensure_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    return path

# ---------- Main Framework ----------
class ReconFramework:
    def __init__(self):
        self.logger = Logger()
        self.config = self.load_config()
        self.target = None
        self.output_dir = None

    def load_config(self):
        config_path = Path(__file__).parent / "config.yaml"
        if config_path.exists():
            with open(config_path) as f:
                return yaml.safe_load(f) or {}
        return {}

    def setup_target(self, target: str):
        self.target = target
        self.output_dir = Path(__file__).parent / "output" / target
        ensure_dir(self.output_dir)
        self.logger.info(f"Target: {target}")
        self.logger.info(f"Output: {self.output_dir}")
        self.logger.info(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        Logger.separator()

    def run_module(self, module_name: str):
        if module_name == "subdomain":
            # Get subdomain config from main config
            subdomain_config = self.config.get("subdomain", {})
            # Merge with main config for backward compatibility
            subdomain_config["wordlists"] = self.config.get("wordlists", {})
            
            module = SubdomainModule(
                config=subdomain_config,
                target=self.target,
                output_dir=self.output_dir
            )
            results = module.run()
            self.logger.success(f"Module complete: {len(results)} live hosts")
        else:
            self.logger.error(f"Unknown module: {module_name}")

    def run_all(self):
        modules = self.config.get("modules", {}).get("enabled", ["subdomain"])
        for module in modules:
            self.run_module(module)

def main():

    if "--version" in sys.argv:
        print(f"Y‑Scope {VERSION}")
        sys.exit(0)

    parser = argparse.ArgumentParser(
        description="Recon Framework - Bug Bounty Recon",
        epilog="Example: python3 recon.py -d example.com"
    )
    parser.add_argument("-d", "--domain", required=True, help="Target domain")
    parser.add_argument("-m", "--module", help="Specific module to run")
    parser.add_argument("-y", "--yes", action="store_true", help="Auto-approve prompts")
    parser.add_argument("--no-interactive", action="store_true", help="Disable interactive prompts")
    args = parser.parse_args()

    framework = ReconFramework()
    framework.setup_target(args.domain)

    # Pass interactive flags to module
    if args.yes:
        framework.config["subdomain"] = framework.config.get("subdomain", {})
        framework.config["subdomain"]["auto_yes"] = True
    if args.no_interactive:
        framework.config["subdomain"] = framework.config.get("subdomain", {})
        framework.config["subdomain"]["interactive"] = False

    if args.module:
        framework.run_module(args.module)
    else:
        framework.run_all()

if __name__ == "__main__":
    main()
