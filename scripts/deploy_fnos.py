from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import posixpath
import sys
from typing import Iterable

import paramiko


@dataclass(frozen=True)
class SSHConfig:
    host: str
    port: int
    user: str
    password: str


def parse_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def load_ssh_config(dotenv: Path) -> SSHConfig:
    values = parse_dotenv(dotenv)
    missing = [k for k in ("SSH_HOST", "SSH_PORT", "SSH_USER", "SSH_PASSWORD") if not values.get(k)]
    if missing:
        raise ValueError(f"Missing keys in {dotenv}: {', '.join(missing)}")
    return SSHConfig(
        host=values["SSH_HOST"],
        port=int(values["SSH_PORT"]),
        user=values["SSH_USER"],
        password=values["SSH_PASSWORD"],
    )


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = []
    curr = remote_dir
    while curr not in ("", "/"):
        parts.append(curr)
        curr = posixpath.dirname(curr)
    if curr == "/":
        parts.append("/")
    for p in reversed(parts):
        if p == "/":
            continue
        try:
            sftp.stat(p)
        except FileNotFoundError:
            sftp.mkdir(p)


def upload_file(sftp: paramiko.SFTPClient, local: Path, remote: str) -> None:
    ensure_remote_dir(sftp, posixpath.dirname(remote))
    sftp.put(str(local), remote)


def iter_local_paths(root: Path) -> Iterable[Path]:
    include_files = {
        "pyproject.toml",
        "Dockerfile",
        "docker-compose.yml",
        "README.md",
    }
    for name in include_files:
        p = root / name
        if p.exists():
            yield p

    for base in ("src", "scripts"):
        d = root / base
        if d.exists():
            for p in d.rglob("*"):
                if (
                    p.is_file()
                    and "__pycache__" not in p.parts
                    and p.suffix != ".pyc"
                ):
                    yield p


def run_remote(ssh: paramiko.SSHClient, cmd: str) -> tuple[int, str, str]:
    stdin, stdout, stderr = ssh.exec_command(cmd)
    _ = stdin
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = stdout.channel.recv_exit_status()
    return code, out, err


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy fast-zip-unpack to FnOS via SSH and build Docker image.")
    parser.add_argument(
        "--project-root",
        default=".",
        help="Local project root. Default current directory.",
    )
    parser.add_argument(
        "--dotenv",
        default=".env",
        help="Path to .env containing SSH_HOST/SSH_PORT/SSH_USER/SSH_PASSWORD.",
    )
    parser.add_argument(
        "--remote-dir",
        default=None,
        help="Remote deploy directory. Default: /home/<SSH_USER>/fast-zip-unpack",
    )
    parser.add_argument(
        "--image",
        default="fast-zip-unpack:latest",
        help="Docker image tag to build on remote host.",
    )
    parser.add_argument(
        "--run-compose-up",
        action="store_true",
        help="Run 'docker compose up -d --build' after upload (optional).",
    )
    args = parser.parse_args()

    project_root = Path(args.project_root).resolve()
    dotenv_path = Path(args.dotenv).resolve()
    cfg = load_ssh_config(dotenv_path)
    remote_dir = args.remote_dir or f"/home/{cfg.user}/fast-zip-unpack"

    print(f"[deploy] connecting {cfg.user}@{cfg.host}:{cfg.port}")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(
        hostname=cfg.host,
        port=cfg.port,
        username=cfg.user,
        password=cfg.password,
        timeout=15,
        banner_timeout=15,
        auth_timeout=15,
    )
    try:
        code, out, err = run_remote(ssh, "docker --version")
        if code != 0:
            print("[error] remote docker not available")
            if err:
                print(err.strip())
            return 2
        print(out.strip())

        sftp = ssh.open_sftp()
        try:
            ensure_remote_dir(sftp, remote_dir)
            for local_path in iter_local_paths(project_root):
                rel = local_path.relative_to(project_root).as_posix()
                remote_path = posixpath.join(remote_dir, rel)
                print(f"[upload] {rel}")
                upload_file(sftp, local_path, remote_path)
        finally:
            sftp.close()

        build_cmd = f"cd {remote_dir} && docker build -t {args.image} ."
        print(f"[remote] {build_cmd}")
        code, out, err = run_remote(ssh, build_cmd)
        if out.strip():
            print(out.rstrip())
        if code != 0:
            print("[error] docker build failed")
            if err.strip():
                print(err.rstrip())
            return 3

        if args.run_compose_up:
            compose_cmd = f"cd {remote_dir} && docker compose up -d --build"
            print(f"[remote] {compose_cmd}")
            code, out, err = run_remote(ssh, compose_cmd)
            if out.strip():
                print(out.rstrip())
            if code != 0:
                print("[error] docker compose up failed")
                if err.strip():
                    print(err.rstrip())
                return 4

        print(f"[done] deployed to {cfg.host}:{remote_dir}")
        print("[next] edit docker-compose.yml on FnOS to set watch folder and --delete-source if needed.")
        return 0
    finally:
        ssh.close()


if __name__ == "__main__":
    raise SystemExit(main())
