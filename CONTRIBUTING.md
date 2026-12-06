# Contributing to Green Corridor (Healthcare)

Thank you for your interest in **Green Corridor** (Team Shadow Stack).

## Development Workflow
1. Fork the repository and create a feature branch from `main`.
2. Copy `.env.example` to `.env` locally (never commit `.env`).
3. Keep frontend changes responsive across `320px`–`430px` (Driver PWA) and desktop/tablet viewports (Officer & Hospital portals).
4. Preserve all simulation-only disclaimers (`real_world_signals_connected: false`) — never claim live municipal traffic signal control.
5. Before opening a pull request, run:
   ```powershell
   python -m pytest tests/ -v
   ```
   and verify all frontend JavaScript files with `node --check`.
