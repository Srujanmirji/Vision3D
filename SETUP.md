# Set up Vision3D on a client machine

Open the cloned repository in Codex and ask **“Set up Vision3D on this machine. Start it and verify it in the browser.”** Codex should execute the steps below and report the working URL, which generation provider was tested, and any feature that still needs configuration.

## Windows setup

Install 64-bit Python 3.13, Node.js 24 with Corepack, and Git. Check `py -3.13 --version`, `node --version`, and `corepack.cmd --version` in a fresh PowerShell. If you already have `python.exe` but no `py` launcher, check `python --version` and pass `-PythonExecutable python.exe` to the setup script. Use a short path inside the client's Windows user profile and clone normally. [Python for Windows](https://www.python.org/downloads/windows/) · [Node.js downloads](https://nodejs.org/en/download) · [Git for Windows](https://git-scm.com/install/windows)

From the repository root, run the installer and launch both services. PowerShell's `-ExecutionPolicy Bypass` applies to that one invocation. Follow the device's IT policy if scripts are restricted.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1
node .\scripts\start-local.mjs
```

Open `http://localhost:3000` in Edge or Chrome. On later runs, use the `node` command again. Stop both services with Ctrl+C. If the laptop already uses WSL 2 and you prefer it, clone inside its Linux home directory and use the macOS and Linux commands below. [WSL setup](https://learn.microsoft.com/windows/wsl/install)

Run the Windows backend and frontend checks from the repository root:

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m ruff check app tests
..\.venv\Scripts\python.exe -m mypy app tests
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location
Push-Location frontend
corepack.cmd pnpm lint
corepack.cmd pnpm typecheck
corepack.cmd pnpm test
Pop-Location
```

## macOS and Linux setup

Check `python3.13 --version`, `node --version`, and `corepack --version`. Install missing tools for the current user. One option is `uv python install 3.13` after installing uv, and `nvm install 24` after installing nvm. If Python 3.13 is at a different path, set `PYTHON=/absolute/path/to/python3.13` when running the setup scripts. For macOS login startup and tunnel supervision, use the [Mac client guide](CLIENT_MAC_GUIDE.md). [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Install Python with uv](https://docs.astral.sh/uv/guides/install-python/) · [Install Node.js 24](https://nodejs.org/en/download)

```sh
sh scripts/setup.sh
(cd backend && ../.venv/bin/ruff check app tests && ../.venv/bin/python -m mypy app tests && ../.venv/bin/python -m pytest -q)
(cd frontend && corepack pnpm lint && corepack pnpm typecheck && corepack pnpm test && corepack pnpm build)
sh scripts/start-local.sh
```

Both installers create env files on first run and keep existing settings and model data. For a local-only install, the frontend should proxy `/api` to `127.0.0.1:8000`, the frontend origin should be `http://localhost:3000`, and both public URL settings should be blank. If port 3000 or 8000 is occupied, identify the process before stopping anything. Rebuild after frontend code or build-time environment changes.

Keep the terminal running while you use the app. On later macOS or Linux runs use `sh scripts/start-local.sh` and press Ctrl+C to stop both services.

## Enable generation

Use the existing configured provider if it works. For offline single-photo generation on native x64 Windows, install the Visual Studio **Desktop development with C++** workload with MSVC and the Windows SDK. Open its x64 Developer PowerShell and run the command below. This installs TripoSR into a separate venv, checks for a working OpenGL 3.3 context for texture baking, downloads the weights, and adds `LOCAL_TRIPOSR_HOME` after those checks pass. Existing provider settings are preserved. If you set paths manually on Windows, use quoted absolute paths such as `"C:/Users/Name/vision3d-triposr"`. [Visual Studio build tools options](https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local-triposr-windows.ps1
```

On macOS or Linux, use the shell installer for TripoSR. On macOS, the existing Stable Fast 3D installer is also available. TripoSR uses CPU inference on Windows and Linux. Allow time and disk space for PyTorch and the model weights. Restart the launcher after changing backend configuration. [Local TripoSR setup](DEPLOYMENT.md#local-triposr-recommended-on-a-mac) · [Stable Fast 3D setup](DEPLOYMENT.md#local-stable-fast-3d-main-model-on-a-mac)

```sh
sh scripts/setup-local-triposr.sh
```

```dotenv
LOCAL_TRIPOSR_HOME="$HOME/vision3d-triposr"
```

If local installation fails, keep the website running and report the failed dependency or hardware check. A configured Hugging Face Space is another generation option if the client authorizes external processing. Keep `HF_TOKEN` in `backend/.env`. The shared demo Space is an opt-in setting with variable availability. For gated weights or model terms that need acceptance, use the client's own account. See [the deployment guide](DEPLOYMENT.md#local-stable-fast-3d-main-model-on-a-mac).

- Four-photo reconstruction and texture rebuilding require the optional local Hunyuan runtime. Enable them after verifying the provider on the target machine. [Hunyuan setup](DEPLOYMENT.md#optional-hybrid-shape-hunyuan3d-2mini)
- The 20–120-photo Scan mode requires a compatible Apple Object Capture backend. Leave `LOCAL_SCAN_BINARY` unset on a Windows-only installation.

## Verify the handoff

On Windows, run `curl.exe` in place of `curl` and `NUL` in place of `/dev/null`. Run these in another terminal while the launcher is running. The first request retries while both services start.

```sh
curl --fail --silent --show-error --retry 10 --retry-connrefused --retry-delay 1 http://localhost:3000/api/health/live
curl --fail --silent --show-error --output /dev/null http://localhost:3000/
curl --silent --show-error http://localhost:3000/api/health
curl --fail --silent --show-error http://localhost:3000/api/health/ready
```

Open the site in the client's browser. A degraded `/api/health` response or a readiness 503 with `PROVIDER_UNAVAILABLE` means the site may be reachable while generation still needs configuration. A ready response only checks configuration and storage. Once a provider is ready, use the bundled `verification/reconstruction/inputs/shoes.jpg` to generate a real model, orbit it, and download a GLB. For a hosted provider, confirm external processing is authorized before uploading. Report the test result and the provider that actually ran.

## Public website and phone QR

When the request includes a public domain, use the client's approved hosting account and [deployment guide](DEPLOYMENT.md). The frontend needs a public HTTPS origin, and its `/api` proxy needs a reachable HTTPS backend with a persistent data directory. Set the matching public origins, verify the API through the published site, and test QR capture and AR on a compatible phone. Verify ambiguous account, DNS, and billing decisions before making those changes.
