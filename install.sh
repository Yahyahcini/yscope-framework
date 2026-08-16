#!/bin/bash

echo "🚀 Installing Recon Framework..."
echo ""

# Install Python dependencies
echo "[1/5] Installing Python dependencies..."
pip3 install -r requirements.txt

# Install Go tools (essential)
echo "[2/5] Installing Go tools..."

# Install subfinder
echo "  → Installing subfinder..."
go install -v github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest

# Install assetfinder
echo "  → Installing assetfinder..."
go install -v github.com/tomnomnom/assetfinder@latest

# Install dnsx
echo "  → Installing dnsx..."
go install -v github.com/projectdiscovery/dnsx/cmd/dnsx@latest

# Install httpx (Go version)
echo "  → Installing httpx..."
go install -v github.com/projectdiscovery/httpx/cmd/httpx@latest

# Install massdns (if not installed)
if ! command -v massdns &> /dev/null; then
    echo "  → Installing massdns..."
    git clone https://github.com/blechschmidt/massdns.git /tmp/massdns
    cd /tmp/massdns
    make
    sudo make install
    cd ~/yscope-framework
    rm -rf /tmp/massdns
fi

# Install amass (if not installed)
if ! command -v amass &> /dev/null; then
    echo "  → Installing amass..."
    sudo apt-get install -y amass
fi

# Install httpx-toolkit (Kali alternative)
if ! command -v httpx-toolkit &> /dev/null; then
    echo "  → Installing httpx-toolkit..."
    sudo apt-get install -y httpx-toolkit 2>/dev/null || pip3 install httpx-toolkit
fi

# Add Go binaries to PATH
echo "[4/5] Adding Go tools to PATH..."
export PATH=$PATH:~/go/bin
echo 'export PATH=$PATH:~/go/bin' >> ~/.bashrc

# Make main script executable
echo "[5/5] Making scripts executable..."
chmod +x recon.py

echo ""
echo "✅ Installation complete!"
echo ""
echo "📝 Usage:"
echo "  python3 ~/yscope-framework/recon.py -d example.com"
echo ""
echo "Or add alias for easier use:"
echo "  echo 'alias recon=\"python3 ~/yscope-framework/recon.py\"' >> ~/.bashrc"
echo "  source ~/.bashrc"
echo ""
echo "Then run: recon -d example.com"
