<p align="center">
  <img src="https://img.shields.io/badge/Y‑Scope-1.0.0-4CAF50?style=for-the-badge&logo=github&logoColor=white" alt="Y‑Scope">
</p>

<div align="center">
  <h1>🚀 Y‑Scope</h1>
  <p><strong>Intelligent Reconnaissance for Bug Bounty</strong></p>
  <p><i>Automated subdomain discovery and live host enumeration — built for speed, accuracy, and resilience.</i></p>
</div>

<p align="center">
  <a href="#-quick-start"><img src="https://img.shields.io/badge/Quick_Start-⚡-blue?style=flat-square" alt="Quick Start"></a>
  <a href="#-features"><img src="https://img.shields.io/badge/Features-✨-yellow?style=flat-square" alt="Features"></a>
  <a href="#-installation"><img src="https://img.shields.io/badge/Installation-📦-green?style=flat-square" alt="Installation"></a>
  <a href="#-usage"><img src="https://img.shields.io/badge/Usage-🚀-cyan?style=flat-square" alt="Usage"></a>
  <a href="#-output"><img src="https://img.shields.io/badge/Output-📁-orange?style=flat-square" alt="Output"></a>
  <a href="#-license"><img src="https://img.shields.io/badge/License-MIT-ff69b4?style=flat-square" alt="License"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-production-brightgreen?style=for-the-badge" alt="Status: Production">
  <img src="https://img.shields.io/badge/license-MIT-4CAF50?style=for-the-badge" alt="MIT License">
  <img src="https://img.shields.io/badge/version-1.0.0-blue?style=for-the-badge" alt="Version 1.0.0">
  <img src="https://img.shields.io/badge/python-3.8+-blue?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/OS-Linux%20|%20macOS%20|%20WSL2-lightgrey?style=for-the-badge" alt="Linux/macOS/WSL2">
</p>

---

## 💡 Concept

**Y‑Scope** is a modular, production‑ready reconnaissance framework that automates the entire subdomain discovery pipeline. It doesn't just find subdomains — it intelligently filters, deduplicates, and probes them to give you a clean list of **live hosts** ready for further testing.

### Why Y‑Scope?

- 🔥 **No More Manual Scripts** — Stop running 6 different tools and manually combining outputs.
- 🧠 **Smart, Not Bloat** — It auto‑installs missing tools, retries failed operations, and degrades gracefully on network failures.
- 🎯 **Focus on Live Hosts** — You don't need a list of 700 subdomains. You need the 42 that are **actually alive**. Y‑Scope gives you exactly that.

---

## ✨ Features

| Feature | Description |
| :--- | :--- |
| **Passive Enumeration** | Subfinder, assetfinder, and amass run in parallel for maximum coverage. |
| **Certificate Transparency** | Queries crt.sh, AlienVault, CertSpotter, and HackerTarget for historical subdomains. |
| **Active Brute‑Force** | Uses massdns with a smart fallback wordlist (SecLists download or embedded). |
| **Live Host Probing** | Uses httpx (or httpx‑toolkit) with multi‑port scanning (80,443,8080,8443,7000,8000,8888,9000). |
| **Smart Deduplication** | No more hyphen‑collision bugs. If a subdomain exists, it's counted once. |
| **Resilient Error Handling** | Interactive retries, fallbacks, and auto‑installation of missing tools. |
| **Clean Output** | `final_live_subdomains.txt` + `summary.json` for easy integration. |
| **Colored Console** | Beautiful, readable output with green checks, red errors, and dim progress. |
| **Version Check** | `--version` flag to verify your installation. |

---

## 📦 Installation

### Quick Install (Recommended)

```bash
git clone https://github.com/yourusername/yscope-framework.git
cd yscope-framework
./install.sh

```
### Manual Install

```bash
# Python dependencies
pip3 install -r requirements.txt

# Go tools
go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest
go install github.com/tomnomnom/assetfinder@latest
go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest
go install -v github.com/projectdiscovery/dnsx/cmd/dnsx@latest

# System tools
sudo apt install -y amass massdns

```
### Optional: Global Command

```bash
chmod +x yscope.py
sudo ln -s $(pwd)/yscope.py /usr/local/bin/yscope

```


### 🚀 Usage
```bash
python3 yscope.py -d example.com
```
### Advanced Options

### Advanced Options

| Flag | Description |
|------|-------------|
| `-d, --domain` | Target domain (required) |
| `-m, --module` | Run a specific module (default: `subdomain`) |
| `-y, --yes` | Auto-approve all prompts (for non-interactive runs) |
| `--no-interactive` | Disable interactive prompts (for CI/cron) |
| `--version` | Show version and exit |

### Examples

```bash
# Full scan with interactive prompts
yscope -d example.com

# Auto-approve all prompts
yscope -d example.com -y

# CI mode — no prompts
yscope -d example.com --no-interactive

# Check version
yscope --version
 
