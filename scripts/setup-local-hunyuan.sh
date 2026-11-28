#!/bin/sh
# Install Hunyuan3D-2mini shape generation for Vision3D's optional hybrid step on an Apple Silicon Mac.
# Creates $VISION3D_HUNYUAN_HOME (default ~/vision3d-hunyuan) with its own Python 3.12 venv, the Hunyuan3D-2
# code, the single-photo shape weights (~4.3 GB) and the four-photo Hunyuan3D-2mv weights (~4.9 GB). Safe to
# re-run. Then set LOCAL_HUNYUAN_HOME to that folder.
#
# Licence: Tencent Hunyuan Community License. It does NOT apply in the European Union, the United Kingdom or
# South Korea, and has further conditions (read it at https://github.com/Tencent-Hunyuan/Hunyuan3D-2/blob/main/LICENSE).
# The owner must accept it before installing: VISION3D_ACCEPT_HUNYUAN_LICENSE=1 sh scripts/setup-local-hunyuan.sh
set -eu

[ "${VISION3D_ACCEPT_HUNYUAN_LICENSE:-}" = 1 ] || {
  echo "Read the Tencent Hunyuan Community License first, then re-run with VISION3D_ACCEPT_HUNYUAN_LICENSE=1." >&2
  exit 1
}
home=${VISION3D_HUNYUAN_HOME:-"$HOME/vision3d-hunyuan"}
commit=f8db63096c8282cb27354314d896feba5ba6ff8a

command -v brew >/dev/null || { echo "Homebrew not found; install it from https://brew.sh" >&2; exit 1; }
brew list python@3.12 >/dev/null 2>&1 || brew install python@3.12
python=$(brew --prefix python@3.12)/bin/python3.12

mkdir -p "$home"
if [ ! -d "$home/Hunyuan3D-2/.git" ]; then
  git clone -q https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git "$home/Hunyuan3D-2"
fi
git -C "$home/Hunyuan3D-2" fetch -q --depth 1 origin "$commit" 2>/dev/null || true
git -C "$home/Hunyuan3D-2" checkout -q "$commit"

[ -x "$home/venv/bin/python" ] || "$python" -m venv "$home/venv"
pip="$home/venv/bin/python -m pip"
$pip install --quiet --upgrade pip setuptools wheel
# Shape generation only: the texture stage needs CUDA rasterisers that do not build on macOS.
$pip install --quiet torch torchvision diffusers "transformers<4.50" accelerate einops omegaconf safetensors \
  huggingface-hub trimesh pymeshlab scikit-image opencv-python-headless tqdm rembg onnxruntime
"$home/venv/bin/python" - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("tencent/Hunyuan3D-2mini", allow_patterns=[
    "hunyuan3d-dit-v2-mini/config.yaml", "hunyuan3d-dit-v2-mini/model.fp16.safetensors",
    "hunyuan3d-vae-v2-mini/config.yaml", "hunyuan3d-vae-v2-mini/model.fp16.safetensors",
])
snapshot_download("tencent/Hunyuan3D-2mv", allow_patterns=[
    "hunyuan3d-dit-v2-mv/config.yaml", "hunyuan3d-dit-v2-mv/model.fp16.safetensors",
])
import rembg  # four-photo mode removes backgrounds; fetch u2net now so jobs never download
rembg.new_session("u2net")
PY
echo "Installed. Start the backend with LOCAL_HUNYUAN_HOME=$home to enable the hybrid step and four-photo mode."
