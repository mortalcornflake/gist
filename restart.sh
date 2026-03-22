#!/bin/bash
cd "$(dirname "$0")"
pkill -f "uvicorn main:app.*--port 8006" && echo "Sent SIGTERM, systemd will restart" || echo "Process not found"
