<p align="center"><img src="assets/remobar.png" width="92" alt="RemoBar icon"></p>

# RemoBar

A keyboard-first Windows launcher for apps, folders, files and browser history. Search runs locally in a standalone PyQt6 process. A second launch brings the existing window forward.

**راهنمای سریع فارسی** — پس از نصب، فایل RemoBar.cmd را اجرا کنید. با Alt+Space پنجره را باز کنید. برای تغییر میان‌بر یا تأخیر تایپ روی چرخ‌دنده بزنید. برای خروج کامل از منوی کنار ساعت ویندوز استفاده کنید.

## Download for Windows

Download `RemoBar.exe` from the Releases page and open it. It runs independently and does not require Python. Keep the executable in a permanent folder before enabling startup or creating a desktop shortcut. In Settings, choose a theme, enable startup at sign-in or create a desktop shortcut.

## Install from source

Use 64-bit Windows with Python 3.14. From the repository root in PowerShell run

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\RemoBar.cmd
~~~

Use `RemoBar.cmd --background` to start in the notification area. For diagnostic output run `.\.venv\Scripts\python.exe -m src.spotlight_app`.

## Search and controls

- Press **Alt+Space** to toggle the window. Hover over the tray icon to see the registered shortcut if another app claimed your first choice.
- Type a name, a path or a URL. Use ↑ and ↓ to select, Enter to open and Esc to hide.
- Click the gear to choose a shortcut and a typing delay between 30 and 500 ms. The default is 85 ms. Shorter delays issue more searches while typing.
- Use the tray menu to pause shortcuts, refresh the index, clear local history or quit.

The first scan starts after a short delay. Background updates run roughly every 15 minutes. Scanning is bounded, so some folders or new files may not appear immediately. Browser results depend on readable local profiles.

## Privacy and storage

RemoBar reads local browser history, file metadata and application shortcuts. It records usage for ranking. Indexed records are encrypted with AES-GCM and the key is protected with Windows DPAPI. Full-text lookup uses an in-memory SQLite index. Settings use Qt's per-user Windows settings store.

The index lives in `%LOCALAPPDATA%\RemoBar\spotlight`. Clearing history removes the local index and learned preferences. Later scans may repopulate results from the source files and browsers. Opening a web result sends the URL to your browser.

## Development

~~~powershell
.\.venv\Scripts\python -m unittest discover -s tests
.\.venv\Scripts\python -m tests.smoke
.\.venv\Scripts\python -m tests.benchmark
~~~

The smoke test uses an offscreen Qt window, temporary preferences and a temporary index. It briefly registers real Windows shortcuts. The benchmark checks 100 distinct searches across 5,000 synthetic records and reports median and p95 engine latency. Results vary by machine.

The application entry point is `src/spotlight_app.py`. Search adapters, ranking, storage and caching live in `src/spotlight_search`. The floating window lives in `src/ui/universal_spotlight.py`.

## Reporting issues

Include the Windows build, Python version, steps to reproduce and expected behavior. Use synthetic file names and URLs. Keep browser history, databases and key files out of reports. See [security guidance](SECURITY.md) and [release notes](CHANGELOG.md).
