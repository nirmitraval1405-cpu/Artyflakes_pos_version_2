# Artyflakes POS — Custom Local Print Agent (No Third-Party Apps)

A lightweight Python service written specifically for Artyflakes POS that runs on `http://127.0.0.1:9191` and sends barcode labels, price tags, receipts, invoices, and reports **directly to any Windows printer without Chrome's print preview dialog**.

## How It Works
1. POS frontend sends HTML/CSS/SVG barcode pages to `http://127.0.0.1:9191/print`.
2. Agent renders each page with headless Chrome or Microsoft Edge (already installed on Windows) to an exact millimeter-sized PDF (`50.8 x 25.4 mm`, `80 mm`, `A4`, `A5`, etc.).
3. `pypdfium2` + `Pillow` rasterize the PDF cleanly at your chosen DPI (`203 DPI` crisp monochrome for thermal barcodes).
4. `pywin32` prints directly through the Windows spooler (`win32print` / `win32ui`) to your chosen printer.

## Quick Start (This Computer)
Double-click `start_print_agent.bat` (or run from PowerShell):
```powershell
cd d:\Artyflakes-pos_backup\deployment_ready
.\.venv\Scripts\python.exe print_agent\print_agent.py
```

## Setup on Any Other Windows Shop PC
```powershell
pip install -r print_agent\requirements.txt
start_print_agent.bat
```
- To auto-start on Windows login: press `Win + R`, type `shell:startup`, and drop a shortcut to `start_print_agent.bat` inside that folder.

## Security
- Binds strictly to `127.0.0.1:9191` (never exposed to LAN or internet).
- Enforces origin allowlist (`AGENT_ALLOWED_ORIGINS` env var; defaults to localhost + `pos.hiteshartcraft.com`).
- Validates printer names against live Windows printers, caps pages/copies/payload size, and accepts only rendered HTML (no raw shell commands).
