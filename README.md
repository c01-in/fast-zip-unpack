# fast-zip-unpack

Extractor for large media ZIP files, optimized for:

- `store` (method `0`): direct byte-copy.
- `deflate` (method `8`): streaming inflate.

Default behavior keeps source ZIP after successful extraction.

## Local CLI

Install:

```powershell
cd C:\Users\Administrator\Documents\git\fast-zip-unpack
python -m pip install -e .
```

Inspect one ZIP:

```powershell
fzu inspect "C:\data\01.zip"
```

Extract one ZIP:

```powershell
fzu extract "C:\data\01.zip" -o "C:\data\out"
```

Process all ZIP files in one folder once:

```powershell
fzu folder "C:\data\incoming" -o "C:\data\out"
```

Process all ZIP files in one folder once, unzip to the same directory as each ZIP (default):

```powershell
fzu folder "C:\data\incoming"
```

Watch one folder continuously (recursive):

```powershell
fzu watch "C:\data\incoming" --recursive
```

Watch multiple folders continuously:

```powershell
fzu watch "C:\data\incomingA" "D:\downloads\zip_inbox" --recursive
```

Delete source ZIP after extraction:

```powershell
fzu watch "C:\data\incoming" --recursive --delete-source
```

## Download-Safety Strategy

`watch` mode avoids processing active downloads by requiring ZIP files to stay unchanged for a stability window:

- Tracks both file size and mtime.
- Only processes files unchanged for `--stable-seconds` (default `45`).
- Scans on `--scan-interval` (default `10` seconds).
- If a ZIP is incomplete/corrupted at current fingerprint, it will not retry until that file changes.

Tune example:

```powershell
fzu watch "C:\data\incoming" --recursive --stable-seconds 120 --scan-interval 15
```

## Docker

Build:

```bash
docker build -t fast-zip-unpack:latest .
```

This image defaults to `watch` mode, so pass one or more folders:

```bash
docker run --rm -v /mnt/data:/data fast-zip-unpack:latest /data/incoming --recursive
```

With custom stability settings:

```bash
docker run --rm -v /mnt/data:/data fast-zip-unpack:latest /data/incoming --recursive --stable-seconds 120 --scan-interval 15
```

Watch multiple folders in Docker:

```bash
docker run --rm -v /mnt/data:/data fast-zip-unpack:latest /data/incoming /data/incoming2 --recursive
```

Run one-shot folder mode in Docker:

```bash
docker run --rm --entrypoint fzu -v /mnt/data:/data fast-zip-unpack:latest folder /data/incoming -o /data/out
```

## FnOS Control Panel Settings

If you start from FnOS UI (container create page), use these rules:

- Port mapping: leave empty (this container is a worker, no service port).
- Storage mapping decides access scope. Environment variables do not grant filesystem permissions.
- To access all user folders, map host `/` to container `/hostfs` (read-write) and run container as root (`uid=0`, `gid=0`).
- Recommended env defaults:
  - `FZU_WATCH_FOLDERS=/hostfs`
  - `FZU_RECURSIVE=1`
  - `FZU_DELETE_SOURCE=0`
  - `FZU_STABLE_SECONDS=90`
  - `FZU_SCAN_INTERVAL=10`
  - `FZU_ERROR_RETRY_SECONDS=300`
- If you want narrower scope, replace `/` with specific NAS roots (for example `/vol1` -> `/hostfs/vol1`) and set `FZU_WATCH_FOLDERS` accordingly.

## Deploy To FnOS

Put SSH settings in `.env`:

```dotenv
SSH_HOST=your-fnos-host
SSH_PORT=your-ssh-port
SSH_USER=your-admin-user
SSH_PASSWORD=your_password
```

Deploy and build image on FnOS:

```powershell
python scripts\deploy_fnos.py --project-root . --dotenv .env
```

Remote project path default:

```text
/home/<SSH_USER>/fast-zip-unpack
```
