# fast-zip-unpack v0.1.0

Initial public release focused on high-throughput ZIP extraction for NAS/FnOS media workflows.

## Highlights

- Supports ZIP `store` (method `0`) and `deflate` (method `8`)
- Fast extraction CLI: `inspect`, `extract`, `unwrap`
- Batch workflows: `folder` and `watch` modes
- Multi-folder recursive watch support
- Download-safe stability window (`size + mtime`)
- Docker/FnOS ready defaults via `FZU_*` environment variables
- Default keep-source behavior (`--delete-source` optional)

## Reliability Improvements

- CRC32 + uncompressed-size validation after extraction
- Better retry behavior for watch mode failures
- “Target exists” treated as processed for idempotent watch runs
- Improved filename decoding for mixed ZIP metadata encodings

## Deployment

- Container entrypoint supports env-driven watch configuration
- Includes `scripts/deploy_fnos.py` for SSH-based remote build/deploy

## Recommended GitHub Topics

`zip` `extractor` `mkv` `nas` `fnos` `docker` `self-hosted` `automation` `media`
