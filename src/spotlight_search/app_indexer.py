"""Incremental Windows Application Indexer (Start Menu, Registry App Paths, UWP, Built-ins)."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
import winreg
from pathlib import Path
from typing import Dict, List, Optional

from .models import IndexItem, ItemType

logger = logging.getLogger("lumabar.spotlight.app_indexer")

_SKIP_LNK_WORDS = ("uninstall", "unins000", "readme", "help", "manual", "license", "website", "visit ")

_BUILTIN_APPS = [
    ("Calculator", "calc.exe", "Windows Calculator", "calc calculator ماشین حساب"),
    ("Notepad", "notepad.exe", "Windows Text Editor", "notepad نوت پد یادداشت"),
    ("File Explorer", "explorer.exe", "Windows File Manager", "explorer files پوشه فایل"),
    ("Command Prompt", "cmd.exe", "Windows Command Line", "cmd terminal command prompt"),
    ("Windows PowerShell", "powershell.exe", "PowerShell Terminal", "powershell terminal پاورشل"),
    ("Task Manager", "taskmgr.exe", "System Processes & Performance", "taskmgr task manager تسک منیجر"),
    ("Windows Settings", "ms-settings:", "System Settings", "settings تنظیمات کنترل"),
    ("Control Panel", "control.exe", "Classic Control Panel", "control panel کنترل پنل"),
    ("Paint", "mspaint.exe", "Image Editor", "paint mspaint نقاشی"),
    ("Snipping Tool", "snippingtool.exe", "Screenshot Tool", "snip screenshot اسکرین شات"),
]

_WINDOWS_SETTINGS_AND_CPL = [
    ("Display Settings", "ms-settings:display", "Windows Settings · Display & Resolution", "display monitor screen resolution تنظیمات صفحه نمایش مانیتور"),
    ("Sound Settings", "ms-settings:sound", "Windows Settings · Audio & Output", "sound audio volume speaker mic تنظیمات صدا صوت میکروفون"),
    ("Network & Internet Settings", "ms-settings:network", "Windows Settings · Network & Wi-Fi", "network internet wifi ethernet تنظیمات شبکه اینترنت"),
    ("Wi-Fi Settings", "ms-settings:network-wifi", "Windows Settings · Wireless", "wifi wireless وای فای"),
    ("Bluetooth & Devices", "ms-settings:bluetooth", "Windows Settings · Bluetooth & Printers", "bluetooth devices mouse printer بلوتوث دستگاه"),
    ("Installed Apps & Features", "ms-settings:appsfeatures", "Windows Settings · Apps & Uninstall", "apps features uninstall برنامه ها حذف"),
    ("Default Apps", "ms-settings:defaultapps", "Windows Settings · Default Programs", "default apps برنامه پیش فرض"),
    ("Storage Settings", "ms-settings:storagesense", "Windows Settings · Disk & Storage", "storage disk space cleanup فضا حافظه دیسک"),
    ("Windows Update", "ms-settings:windowsupdate", "Windows Settings · Updates", "windows update آپدیت بروزرسانی"),
    ("Windows Security", "ms-settings:windowsdefender", "Windows Settings · Defender & Firewall", "security defender antivirus firewall امنیت ویندوز آنتی ویروس"),
    ("Personalization & Themes", "ms-settings:personalization", "Windows Settings · Themes & Wallpaper", "personalization theme wallpaper dark mode تم پس زمینه"),
    ("Power & Battery", "ms-settings:powersleep", "Windows Settings · Power & Sleep", "power battery sleep انرژی باتری"),
    ("Date & Time", "ms-settings:dateandtime", "Windows Settings · Clock & Timezone", "date time clock timezone ساعت تاریخ"),
    ("Language & Region", "ms-settings:regionlanguage", "Windows Settings · Keyboard & Language", "language keyboard region زبان کیبورد"),
    ("Mouse & Touchpad", "ms-settings:mousetouchpad", "Windows Settings · Pointer & Touchpad", "mouse touchpad ماوس تاچ پد"),
    ("Startup Apps", "ms-settings:startupapps", "Windows Settings · Startup Programs", "startup apps boot استارتاپ"),
    ("Programs and Features", "control.exe appwiz.cpl", "Control Panel · Uninstall Programs", "control panel programs uninstall کنترل پنل حذف برنامه"),
    ("Network Connections", "control.exe ncpa.cpl", "Control Panel · Network Adapters & IP", "control panel network adapter ethernet ip dns کنترل پنل کارت شبکه"),
    ("System Properties", "control.exe sysdm.cpl", "Control Panel · System & Environment", "control panel system properties کنترل پنل سیستم"),
    ("Environment Variables", "rundll32.exe sysdm.cpl,EditEnvironmentVariables", "Control Panel · Path & Env Vars", "environment variables path متغیر محیطی"),
    ("Sound Control Panel", "control.exe mmsys.cpl", "Control Panel · Classic Audio", "control panel sound audio کنترل پنل صدا"),
    ("Power Options", "control.exe powercfg.cpl", "Control Panel · Power Plans", "control panel power plan کنترل پنل پاور باتری"),
    ("Windows Firewall", "control.exe firewall.cpl", "Control Panel · Firewall", "control panel firewall فایروال کنترل پنل"),
    ("Device Manager", "devmgmt.msc", "Windows · Hardware & Drivers", "device manager drivers hardware دیوایس منیجر درایور"),
    ("Disk Management", "diskmgmt.msc", "Windows · Partitions & Volumes", "disk management partition مدیریت دیسک پارتیشن"),
    ("Windows Services", "services.msc", "Windows · Background Services", "services background سرویس ها"),
    ("Registry Editor", "regedit.exe", "Windows · Registry", "regedit registry رجیستری"),
    ("Resource Monitor", "resmon.exe", "Windows · CPU, RAM & Disk Monitor", "resource monitor cpu ram disk"),
]



def _resolve_lnk(lnk_path: str, shell_obj) -> tuple[str, str]:
    """Return (target_path, icon_location) for a .lnk shortcut."""
    if shell_obj is None:
        return lnk_path, lnk_path
    try:
        sc = shell_obj.CreateShortCut(lnk_path)
        target = (sc.Targetpath or "").strip()
        icon = (sc.IconLocation or "").split(",")[0].strip()
        if not icon or not os.path.exists(icon):
            icon = target if (target and os.path.exists(target)) else lnk_path
        return (target or lnk_path), icon
    except Exception:
        return lnk_path, lnk_path


class AppIndexer:
    """Discovers installed desktop, Start Menu, Registry, and UWP applications."""

    def __init__(self):
        self._seen_mtimes: Dict[str, float] = {}
        self._uwp_loaded = False

    def collect(self, include_uwp: bool = True) -> List[IndexItem]:
        items: Dict[str, IndexItem] = {}
        now = time.time()

        # 1. Built-in Windows utilities, Settings/Control Panel
        for title, target, desc, extra in (_BUILTIN_APPS + _WINDOWS_SETTINGS_AND_CPL):
            iid = f"app:builtin:{target.lower()}"
            icon = target if target.endswith(".exe") else ""
            items[iid] = IndexItem(
                item_id=iid,
                item_type=ItemType.APP,
                title=title,
                subtitle=desc,
                target=target,
                icon_path=icon,
                extra=extra,
            )

        # 2. Start Menu & Desktop .lnk shortcuts
        shell_obj = None
        com_inited = False
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            com_inited = True
            shell_obj = win32com.client.Dispatch("WScript.Shell")
        except Exception:
            shell_obj = None

        try:
            lnk_roots = [
                os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
                os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
                str(Path.home() / "Desktop"),
                os.path.expandvars(r"%PUBLIC%\Desktop"),
            ]
            for root in lnk_roots:
                if not root or not os.path.isdir(root):
                    continue
                for dirpath, _, filenames in os.walk(root):
                    for fn in filenames:
                        if not fn.lower().endswith(".lnk"):
                            continue
                        stem = fn[:-4]
                        stem_l = stem.lower()
                        if any(bad in stem_l for bad in _SKIP_LNK_WORDS):
                            continue
                        full_lnk = os.path.join(dirpath, fn)
                        try:
                            mtime = os.path.getmtime(full_lnk)
                        except OSError:
                            continue
                        if self._seen_mtimes.get(full_lnk) == mtime:
                            continue
                        self._seen_mtimes[full_lnk] = mtime

                        target, icon_path = _resolve_lnk(full_lnk, shell_obj)
                        iid = f"app:lnk:{stem_l}"
                        if iid not in items:
                            items[iid] = IndexItem(
                                item_id=iid,
                                item_type=ItemType.APP,
                                title=stem,
                                subtitle=Path(target).name if target else "Application",
                                target=full_lnk,  # launching .lnk preserves args & working dir
                                icon_path=icon_path,
                                last_accessed=0.0,
                                extra=Path(target).stem if target else "",
                            )
        finally:
            shell_obj = None
            if com_inited:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

        # 3. Registry App Paths
        reg_roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
        ]
        for hkey, subkey in reg_roots:
            try:
                with winreg.OpenKey(hkey, subkey) as key:
                    count = winreg.QueryInfoKey(key)[0]
                    for i in range(count):
                        try:
                            exe_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, exe_name) as sub:
                                val, _ = winreg.QueryValueEx(sub, None)
                                exe_path = str(val).strip().strip('"')
                                if not exe_path or not os.path.exists(exe_path):
                                    continue
                                stem = Path(exe_name).stem
                                iid = f"app:reg:{stem.lower()}"
                                if iid not in items and f"app:lnk:{stem.lower()}" not in items:
                                    items[iid] = IndexItem(
                                        item_id=iid,
                                        item_type=ItemType.APP,
                                        title=stem.replace("-", " ").replace("_", " ").title(),
                                        subtitle=exe_name,
                                        target=exe_path,
                                        icon_path=exe_path,
                                        extra=exe_name,
                                    )
                        except OSError:
                            continue
            except OSError:
                continue

        # 4. UWP / StartApps (run once per session to keep background CPU near 0)
        if include_uwp and not self._uwp_loaded:
            self._uwp_loaded = True
            items.update(self._collect_uwp_apps(existing_titles={v.title.lower() for v in items.values()}))

        return list(items.values())

    def _collect_uwp_apps(self, existing_titles: set[str]) -> Dict[str, IndexItem]:
        found: Dict[str, IndexItem] = {}
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return found
            data = json.loads(proc.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            for entry in data:
                name = (entry.get("Name") or "").strip()
                app_id = (entry.get("AppID") or "").strip()
                if not name or not app_id:
                    continue
                name_l = name.lower()
                if name_l in existing_titles or any(bad in name_l for bad in _SKIP_LNK_WORDS):
                    continue
                # Only add Store/UWP apps (contain '!' in AppID) or missing desktop apps
                if "!" in app_id:
                    iid = f"app:uwp:{app_id.lower()}"
                    found[iid] = IndexItem(
                        item_id=iid,
                        item_type=ItemType.APP,
                        title=name,
                        subtitle="Windows App",
                        target=f"shell:AppsFolder\\{app_id}",
                        extra=name_l,
                    )
        except Exception as exc:
            logger.debug("UWP Get-StartApps skipped: %s", exc)
        return found
