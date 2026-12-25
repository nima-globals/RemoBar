# RemoBar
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

| Input | Enter opens |
| --- | --- |
| `g: تهران` or `google: Qt docs` | Google in the default browser |
| `f: budget` or `files: invoice.pdf` | Windows Explorer search |
| `G:\Projects` | Existing folder on drive G |
| `example.org` | Website |

If every visible text match scores below 0.80, Google comes first. Press ↓ then Enter for Explorer. Explicit paths and recognized URLs take precedence over automatic suggestions. Only activating Google sends the query to Google. Explorer coverage depends on Windows search settings.

Sign-in starts the tray process silently. If it fails, check Windows Settings → Apps → Startup and re-enable the option in RemoBar after moving the executable. Source builds need their virtual environment and project drive available at login.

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

## Build the Windows release

After installing the source dependencies, build the portable executable with PyInstaller:

~~~powershell
.\.venv\Scripts\python -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python -m PyInstaller -y RemoBar.spec
Get-FileHash dist\RemoBar.exe
~~~

The portable executable appears in `dist`. Building an installer also requires Inno Setup 6 and a separately maintained local installer script; that script is not included in the repository. RemoBar source is distributed under [GPL-3.0-only](LICENSE). Dependencies retain their respective licenses.

## Reporting issues

Include the Windows build, Python version, steps to reproduce and expected behavior. Use synthetic file names and URLs. Keep browser history, databases and key files out of reports. See [security guidance](SECURITY.md) and [release notes](CHANGELOG.md).
