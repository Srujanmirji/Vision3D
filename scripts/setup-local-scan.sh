#!/bin/sh
# Build Vision3D's Scan-mode helper: Apple Object Capture (RealityKit), free and built into macOS on
# Apple-silicon Macs. Needs the Xcode Command Line Tools (xcode-select --install). Nothing is downloaded.
# Then set LOCAL_SCAN_BINARY to the printed path in backend/.env and restart the backend.
set -eu

home=${VISION3D_SCAN_HOME:-"$HOME/vision3d-scan"}
source_file=$(cd "$(dirname "$0")/../backend/local_scan" && pwd)/scan.swift

[ "$(uname -s)" = Darwin ] || { echo "Scan mode needs macOS." >&2; exit 1; }
[ "$(uname -m)" = arm64 ] || echo "Warning: Object Capture is supported on Apple silicon; this Mac may refuse it." >&2
command -v swiftc >/dev/null || { echo "swiftc not found: run xcode-select --install" >&2; exit 1; }

mkdir -p "$home"
swiftc -O "$source_file" -o "$home/vision3d-scan"
echo "Built $home/vision3d-scan"
echo "Add to backend/.env:  LOCAL_SCAN_BINARY=$home/vision3d-scan"
