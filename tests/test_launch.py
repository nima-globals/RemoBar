"""Regression tests for independent Spotlight launch and shortcuts."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src import spotlight_app



class SpotlightLaunchTests(unittest.TestCase):
    def test_startup_command(self):
        command = spotlight_app.executable_command()
        self.assertIn(str(spotlight_app.ROOT / "run_app.py"), command)
        self.assertTrue(command.endswith('" --background'))
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(spotlight_app.executable_command(), f'"{sys.executable}" --background')

    def test_starting_instance_receives_show_after_listener_starts(self):
        from PyQt6.QtWidgets import QApplication as QCoreApplication

        app = QCoreApplication.instance() or QCoreApplication([])
        channel = "test-" + uuid4().hex + "-"
        code = (
            "from PyQt6.QtCore import QSharedMemory; "
            "from src import spotlight_app as s; "
            f"s.PREFIX={channel!r}; "
            "lock=QSharedMemory(s.PREFIX+'lock'); assert lock.create(1); "
            "print('locked', flush=True); "
            "import time; time.sleep(1); "
            "from PyQt6.QtCore import QCoreApplication, QTimer; "
            "app=QCoreApplication([]); "
            "s.listen(app, 'search', lambda msg: (print(msg, flush=True), app.quit())); "
            "QTimer.singleShot(5000, app.quit); app.exec()"
        )
        child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "locked")
            lock = Mock()
            lock.create.return_value = False
            with patch.object(spotlight_app, "PREFIX", channel):
                self.assertFalse(spotlight_app._acquire_or_forward(lock, True, timeout=4))
            self.assertEqual(child.communicate(timeout=6)[0].strip(), "show")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()

    def test_exiting_instance_lock_can_be_taken_over(self):
        lock = Mock()
        lock.create.side_effect = [False, False, True]
        with patch.object(spotlight_app, "send", return_value=False), patch.object(spotlight_app.time, "sleep"):
            self.assertTrue(spotlight_app._acquire_or_forward(lock, True))


