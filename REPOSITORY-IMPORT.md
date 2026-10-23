# Repository import notes

This repository contains the LexFlow application source, tests, documentation,
presentation material, public research samples, and pinned local model files.

## Git LFS

Model weights under `backend/models/` use Git LFS. Install LFS before cloning:

```bash
git lfs install
git clone <repository-url>
```

The initial LFS payload is approximately 1.4 GB. Video and audio samples below
GitHub's individual file limit remain normal Git objects so a complete clone can
run the local showcase without another asset download.

## Intentionally excluded

The following are machine-specific, generated, duplicated, or sensitive and are
not part of the repository:

- `.env*` except `.env.example`
- local SQLite databases and `.local-vision/`
- Python and Node dependency directories
- Next.js, Vercel, Playwright, test, coverage, and debug output
- downloaded upstream repositories under `.external/`
- packaged offline distributions under `dist/`

These exclusions do not remove source code or the public sample catalog.
Recreate dependencies from the lockfiles and local databases with Alembic.

## Safety

Keep customer material and provider credentials out of Git. Configure secrets
only in a local ignored environment file or the deployment platform's secret
store. The committed `.env.example` contains empty credential fields.
