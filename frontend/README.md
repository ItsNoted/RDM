# Mantine workspace

This frontend provides the responsive RDM interface. Its compiled assets are committed so the application image needs no Node.js runtime.

To rebuild, run `npm ci && npm run build` inside this directory, then run `python3 scripts/stamp_frontend_assets.py` from the repository root.
