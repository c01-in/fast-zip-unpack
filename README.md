# fast-zip-unpack

Fast ZIP extraction for large media workflows on NAS/FnOS.

`fast-zip-unpack` is built for archives that contain huge video files (`.mkv`, `.mp4`, `.ts`) where speed and automation matter more than GUI features.

- Supports `store` (method `0`) with direct byte copy
- Supports `deflate` (method `8`) with streaming inflate
- Folder watch mode with stability window (avoids active downloads)
- Docker-first deployment for self-hosted/NAS environments
- Default behavior keeps source ZIP files safe

## Why This Exists

Many media pipelines receive ZIP files in watched folders. Native extractors are often:

- Too manual for batch workloads
- Too CPU-heavy for NAS background jobs
- Unsafe for in-progress downloads

This tool solves that with a CLI + container worker model.

## Quick Start (1 Minute)

```bash
docker run --rm -v /mnt/data:/data fast-zip-unpack:latest /data/incoming --recursive
```

That starts `watch` mode and automatically extracts stable ZIP files.

## Commands

Inspect one ZIP:

```bash
fzu inspect /data/01.zip
```

Extract one ZIP:

```bash
fzu extract /data/01.zip -o /data/out
```

Watch one or more folders:

```bash
fzu watch /data/incomingA /data/incomingB --recursive
```

Delete source ZIP after extraction (optional):

```bash
fzu watch /data/incoming --recursive --delete-source
```

## Folder Watch Safety

`watch` mode is designed for download folders:

- Waits for unchanged file `size + mtime` before processing
- Uses `--stable-seconds` (default `45`)
- Scans with `--scan-interval` (default `10`)
- Retries unchanged failed fingerprints after `--error-retry-seconds` (default `300`)
- Treats "target already exists" as processed (prevents repeated noise)

## Docker

Build:

```bash
docker build -t fast-zip-unpack:latest .
```

Run watch mode:

```bash
docker run --rm -v /mnt/data:/data fast-zip-unpack:latest /data/incoming --recursive
```

Run one-shot folder mode:

```bash
docker run --rm --entrypoint fzu -v /mnt/data:/data fast-zip-unpack:latest folder /data/incoming
```

## Environment Variables

These can be set in FnOS/Docker UI:

- `FZU_WATCH_FOLDERS` (default: `/data`)
  Multiple folders: `/data/a,/data/b`
- `FZU_RECURSIVE` (default: `1`)
- `FZU_DELETE_SOURCE` (default: `0`)
- `FZU_STABLE_SECONDS` (default: `45`)
- `FZU_SCAN_INTERVAL` (default: `10`)
- `FZU_ERROR_RETRY_SECONDS` (default: `300`)
- `FZU_OUTPUT_DIR` (optional; default extracts to the same directory as each ZIP)

## FnOS Notes

- No port mapping is required
- Access is controlled by storage mapping, not env vars
- Example mapping: host share `NAS` -> container `/nas`
- Then set: `FZU_WATCH_FOLDERS=/nas/Videos/...`

## Deploy To FnOS (SSH Helper)

Put SSH settings in `.env`:

```dotenv
SSH_HOST=your-fnos-host
SSH_PORT=your-ssh-port
SSH_USER=your-admin-user
SSH_PASSWORD=your_password
```

Deploy/build remotely:

```powershell
python scripts\deploy_fnos.py --project-root . --dotenv .env
```

## Release Workflow

Releases are managed on GitHub:

- Tag and merge via PR workflow
- Use GitHub release comments/notes
- Prefer GitHub auto-generated release notes

## License

[MIT](LICENSE)
