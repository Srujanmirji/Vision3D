import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const backend = join(root, "backend");
const frontend = join(root, "frontend");
const windows = process.platform === "win32";
const python = windows ? join(root, ".venv", "Scripts", "python.exe") : join(root, ".venv", "bin", "python");
const next = join(frontend, "node_modules", "next", "dist", "bin", "next");
const backendEnvFile = join(backend, ".env");

if (![python, next, backendEnvFile, join(frontend, ".next", "BUILD_ID")].every(existsSync)) {
  console.error("Install and build Vision3D first. See SETUP.md.");
  process.exit(1);
}

// Capture backend settings without passing its credentials to Next.js.
const frontendEnv = { ...process.env };
delete frontendEnv.HF_TOKEN;
delete frontendEnv.CLOUDFLARE_TUNNEL_TOKEN;
process.loadEnvFile(backendEnvFile);
const backendEnv = { ...process.env };
const children = [];
let stopping = false;

function stop(code, force = false) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  for (const child of children) {
    if (child.exitCode !== null || child.signalCode !== null || !child.pid) continue;
    // Ctrl+C and Ctrl+Break reach each process in the Windows console. Allow graceful shutdown first.
    if (!windows) child.kill("SIGTERM");
  }
  const forceTimer = setTimeout(() => {
    for (const child of children) {
      if (child.exitCode !== null || child.signalCode !== null || !child.pid) continue;
      if (windows) {
        const taskkill = join(process.env.SystemRoot ?? "C:\\Windows", "System32", "taskkill.exe");
        const result = spawnSync(taskkill, ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore", timeout: 3000 });
        if (result.status === 0) continue;
      }
      child.kill("SIGKILL");
    }
  }, force ? 0 : 5000);
  forceTimer.unref();
}

function start(name, executable, args, cwd, env) {
  const child = spawn(executable, args, { cwd, env, stdio: "inherit" });
  children.push(child);
  child.once("error", (error) => {
    if (stopping) return;
    console.error(`${name} failed to start: ${error.message}`);
    stop(1, true);
  });
  child.once("exit", (code, signal) => {
    if (stopping) return;
    console.error(`${name} exited (${code ?? signal}).`);
    stop(1, true);
  });
}

process.on("SIGINT", () => stop(130));
process.on("SIGTERM", () => stop(143));
if (windows) process.on("SIGBREAK", () => stop(130));

start("FastAPI", python, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000",
  "--no-proxy-headers", "--no-access-log"], backend, backendEnv);
start("Next.js", process.execPath, [next, "start", "--hostname", "127.0.0.1", "--port", "3000"], frontend, frontendEnv);
console.log("Vision3D is starting at http://localhost:3000. Press Ctrl+C to stop both services.");
