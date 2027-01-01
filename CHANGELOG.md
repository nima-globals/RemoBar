# Changelog

## 1.1.3

- Show search results immediately, then load Windows icons for visible rows in the background.
- Read website icons from local browser caches without sending requests to websites. Keep the default icon when no match is available.
- Cancel pending icon work as the query changes and cache up to 128 entries.

## 1.1.2

- Stream encrypted records during startup and share repeated folder paths. The in-memory full-text index now stores only search data.
- Update changed entries by row number and keep only the highest-ranked visible results while counting every match.
- Existing encrypted data and settings remain compatible. Source builds require SQLite 3.43 or newer with FTS5.

## 1.1.1

- Stop obsolete ranking work when the query changes. Discard partial results before caching.
- Use built-in icons for ordinary apps and files to avoid Windows shell lookups while typing.
- Speed up fuzzy matching and skip impossible matches. Across 100 missing names (zzq1000 through zzq1099) over 5,000 synthetic report files, median engine time fell from 9.20 to 1.36 ms and p95 from 11.22 to 1.69 ms. This local test excludes UI and indexing time.

## 1.1.0

### Faster search and live results

In a local comparison of 100 name searches over 5,000 synthetic files, median engine latency fell from **20.25 ms to 0.21 ms** compared with v1.0.0. That is about **96× faster** for this workload. The 95th percentile fell from 23.57 ms to 0.27 ms. The benchmark excludes indexing and UI time. Results vary by machine and query.

- Search while the scan runs. New batches appear automatically in the open results.
- Combine `report ext:pdf` with `path:"C:\Users\Alex\Documents"` to narrow results by folder and extension.
- Search GitHub with `gh: python` or YouTube with `yt: piano`.
- Find hidden files and files without extensions in scanned folders.

### تغییرات نسخهٔ ۱٫۱

در آزمون محلی با ۱۰۰ جست‌وجوی نام بین ۵۰۰۰ فایل آزمایشی، میانهٔ زمان پاسخ موتور از **۲۰٫۲۵ به ۰٫۲۱ میلی‌ثانیه** رسید. جست‌وجو در این آزمون حدود **۹۶ برابر سریع‌تر** بود. زمان نمایه‌سازی و نمایش نتایج در این عدد لحاظ نشده است.

- هنگام اسکن، نتایج تازه خودکار نمایش داده می‌شوند.
- با `ext:` و `path:` جست‌وجو را به پسوند و پوشهٔ دلخواه محدود کنید.
- با `gh:` در گیت‌هاب و با `yt:` در یوتیوب جست‌وجو کنید.
- فایل‌های مخفی و بدون پسوند هم در پوشه‌های اسکن‌شده پیدا می‌شوند.

## 1.0.0

- First public Windows installer and portable release.
- Added Google and Explorer shortcuts, low-confidence actions and support for Enter during typing delay.
- Fixed source startup from other working directories and updated settings.

## 0.2.0

- Renamed the application to RemoBar and added a standalone Windows executable.
- Added theme selection, startup at sign-in, and desktop shortcut creation.
- Migrates existing LumaBar settings and index on first launch.

## 0.1.0

- Added standalone Windows launch, tray controls and a dedicated icon.
- Added persistent shortcut and typing delay preferences.
- Discarded obsolete queued searches when the query changes or the window closes.
- Added Windows tests for instance forwarding, preferences and shutdown.
