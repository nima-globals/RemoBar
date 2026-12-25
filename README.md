![RemoBar](docs/banner.png)

# RemoBar · Less hunting. More doing.

[فارسی](#فارسی) · [English](#english) · [Watch the 40-second reel](docs/media/remobar-reel-fa.mp4) · [Desktop demo](docs/media/remobar-demo.mp4)

## English

**Your next move starts with <kbd>Alt</kbd> + <kbd>Space</kbd>.**

Remember the file name but forgot the folder? Type `report ext:pdf`. Ready to code? Type `code` and hit **Enter**. RemoBar puts Windows apps, files, folders and browser history in one search bar.

**[Download for Windows](https://github.com/nima-globals/RemoBar/releases/download/v1.1.0/RemoBar-Setup-1.1.0.exe)** · [Portable EXE](https://github.com/nima-globals/RemoBar/releases/latest/download/RemoBar.exe) · [SHA-256](https://github.com/nima-globals/RemoBar/releases/latest/download/SHA256SUMS.txt)

Unsigned release. Verify the file before running it.

> **96× faster indexed name search** (median **20.25 ms → 0.21 ms** vs **v1.0.0**) in a local benchmark of 100 name queries over 5,000 synthetic files. Indexing and UI time excluded. [See how it was measured](#performance).

![RemoBar narrowing a search to PDFs in Documents](docs/media/filter-example.png)

*The demos show the current source with sample data.*

### Get started in three steps

1. **Download** — Get the Windows x64 installer. For portable use, save RemoBar.exe in a permanent folder and run it directly.
2. **Install** — Run Setup, accept the license and click Install. Open RemoBar from Start if needed. No Python required.
3. **Open the bar** — Press Alt + Space and type an app name. Select with ↑ ↓, open with Enter and hide with Esc.

### What can I type?

- **Local results** · `code` — Find apps, folders, files and sites from your browser history. The first scan may take a moment.
- **File Explorer** · `f: invoice.pdf` — Press Enter to search Windows for a PDF. Type a full folder path to open it directly.
- **Google** · `g: northern lights` — Press Enter to search Google in your browser. Type a website address to go straight there.
- **GitHub** · `gh: python search` or `github: python search` — Open GitHub search in your browser.
- **YouTube** · `yt: design inspiration` or `youtube: design inspiration` — Open YouTube search in your browser.
- **Extension filter** · `report ext:pdf` — Match indexed PDF files. Use `ext:pdf` to browse indexed PDFs.
- **Folder filter** · `report path:"C:\Users\Alex\Documents"` — Restrict results to an indexed folder and its descendants. Combine it with `ext:`.

Use the gear to change the shortcut or theme. Local search stays on your device; choosing a Google, GitHub, or YouTube action sends the query to that service in your browser. Clear the index or quit from the tray.

### Performance

| Indexed files | Queries | Median | 95th percentile |
| ---: | ---: | ---: | ---: |
| 5,000 | 100 | 0.21 ms | 0.27 ms |

One local run of [the benchmark](tests/benchmark.py) timed searches like `report1000` and checked the first result each time. Run `python -m tests.benchmark` from the project root to compare. Hardware, query type and index size affect timing.

<details>
<summary>Index coverage, limits and matching</summary>

### How search works

Apps, browser history, recent items, user folders and non-system fixed drives are indexed in the background. New file batches become searchable during a scan, and the open results refresh as the index changes. The index includes files with any extension, including extensionless and hidden files, in scanned folders.

Coverage is not universal: the scan has a depth limit of 64 and a budget of 15,000 changed items per pass. Some system, build, dependency and cache directories are skipped; inaccessible folders, removable or network drives, and locations outside the configured roots may not be indexed. Later passes can discover more items. File content is not searched. Results can include stale entries after files are moved or deleted. Prefix matches use an in-memory index; fuzzy matching is used when the prefix search finds nothing. Filtered searches scan the current index. The initial scan and startup can take time on large collections.

</details>

## فارسی

<div dir="rtl" lang="fa">

### کمتر بگرد، زودتر شروع کن.

اسم گزارش یادت هست ولی پوشه‌اش نه؟ **Alt + Space** رو بزن و `report ext:pdf` رو تایپ کن. فقط گزارش‌های PDF رو می‌بینی. حالا با **Enter** فایل رو باز کن.

با همین نوار می‌تونی برنامه اجرا کنی، به سایت‌های قبلی برگردی یا مستقیم توی گیت‌هاب و یوتیوب بگردی.

[تماشای ریلز ۴۰ ثانیه‌ای](docs/media/remobar-reel-fa.mp4) · [دموی دسکتاپ](docs/media/remobar-demo.mp4)

**[دانلود برای ویندوز](https://github.com/nima-globals/RemoBar/releases/download/v1.1.0/RemoBar-Setup-1.1.0.exe)** · [بدون نصب](https://github.com/nima-globals/RemoBar/releases/latest/download/RemoBar.exe) · [SHA-256](https://github.com/nima-globals/RemoBar/releases/latest/download/SHA256SUMS.txt)

این نسخه امضای دیجیتال ندارد. قبل از اجرا فایل را بررسی کن.

**جست‌وجوی نام حدود ۹۶ برابر سریع‌تر شد. میانهٔ زمان پاسخ از ۲۰٫۲۵ به ۰٫۲۱ میلی‌ثانیه رسید.** در یک [آزمون محلی](tests/benchmark.py)، ۱۰۰ جست‌وجوی نام بین ۵۰۰۰ فایل آزمایشی انجام شد. زمان ساخت نمایه و نمایش نتایج در این عدد حساب نشده. سرعت روی سیستم‌های مختلف فرق می‌کنه.

دموها با کد فعلی و داده‌های نمونه ساخته شدن.

### نصب در سه قدم

1. **دانلود** — نصاب ویندوز ۶۴ بیتی را بگیر. برای اجرای بدون نصب، RemoBar.exe را در پوشه‌ای ثابت ذخیره و اجرا کن.
2. **نصب** — نصاب را اجرا کن، مجوز را بپذیر و Install را بزن. اگر برنامه باز نشد، از منوی Start اجرایش کن. پایتون لازم نیست.
3. **باز کردن نوار** — کلیدهای Alt + Space را بزن و نام برنامه را بنویس. با کلیدهای بالا و پایین انتخاب کن، با Enter باز کن و با Esc نوار را ببند.

### چی بنویسم؟

- **نتایج محلی** · `code` — برنامه‌ها، پوشه‌ها، فایل‌ها و سایت‌های سابقهٔ مرورگر را پیدا کن. اسکن اول کمی زمان می‌برد.
- **جست‌وجوی فایل** · `f: invoice.pdf` — با Enter فایل PDF را در ویندوز جست‌وجو کن. برای باز کردن مستقیم پوشه، مسیر کاملش را بنویس.
- **گوگل** · `g: northern lights` — با Enter عبارت را در گوگل جست‌وجو کن. اگر آدرس سایت را بنویسی، مستقیم در مرورگر باز می‌شود.
- **گیت‌هاب** · `gh: python search` یا `github: python search` — جست‌وجو را در گیت‌هاب باز کن.
- **یوتیوب** · `yt: design inspiration` یا `youtube: design inspiration` — جست‌وجو را در یوتیوب باز کن.
- **پسوند** · `report ext:pdf` — فایل‌های PDF نمایه‌شده را پیدا کن. `ext:pdf` همهٔ PDFهای نمایه‌شده را نشان می‌دهد.
- **مسیر** · `report path:"C:\Users\Alex\Documents"` — جست‌وجو را به پوشه و زیرپوشه‌های نمایه‌شده محدود کن. می‌توانی با `ext:` ترکیبش کنی.

از چرخ‌دنده میان‌بر یا پوسته را تغییر بده. جست‌وجوی محلی روی دستگاه انجام می‌شود؛ انتخاب گوگل، گیت‌هاب یا یوتیوب عبارت را از طریق مرورگر به همان سرویس می‌فرستد. از منوی کنار ساعت، نمایه را پاک کن یا از برنامه خارج شو.

<details>
<summary>چه فایل‌هایی در نتایج دیده می‌شن؟</summary>

فایل‌ها هنگام اسکن، دسته‌دسته قابل جست‌وجو می‌شوند و نتایج باز به‌روز می‌شوند. همهٔ پسوندها در پوشه‌های اسکن‌شده پشتیبانی می‌شوند؛ محتوای فایل‌ها جست‌وجو نمی‌شود. اسکن به عمق ۶۴ و ۱۵٬۰۰۰ مورد تغییرکرده در هر نوبت محدود است. بعضی پوشه‌های سیستمی، وابستگی‌ها و کش کنار گذاشته می‌شوند. درایو شبکه و قابل‌حمل و مسیرهای خارج از ریشه‌های اسکن ممکن است نمایه نشوند. نتیجهٔ فایل حذف‌شده یا جابه‌جاشده ممکن است باقی بماند.

</details>

</div>

<p align="center">
<img width="48%" src="docs/files.png" alt="File Explorer search">
<img width="48%" src="docs/google.png" alt="Google search">
</p>

[Technical guide / راهنمای فنی انگلیسی](DEVELOPMENT.md) · [GPLv3](LICENSE) · [Security / امنیت](SECURITY.md)
