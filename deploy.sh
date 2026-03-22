#!/bin/bash
# One-shot deploy: install systemd service + restart tunnel
# Run as: bash /home/aaron/projects/gist/deploy.sh
set -e

echo "Installing gist.service..."
sudo cp /home/aaron/projects/gist/gist.service /etc/systemd/system/gist.service
sudo systemctl daemon-reload
sudo systemctl enable gist

# Kill the temporary uvicorn process if running
pkill -f "uvicorn main:app.*--port 8006" 2>/dev/null || true
sleep 1

echo "Starting gist service..."
sudo systemctl start gist

echo "Restarting Cloudflare tunnel..."
sudo systemctl restart cloudflare-tunnel

echo "Verifying..."
sleep 2
curl -s http://localhost:8006/health
echo ""
echo "Done — interpreter.modicum.studio is live"
