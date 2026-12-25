"""Test-only Qt window wrapper: never read or write a developer's settings.

Windows QSettings normally uses the native Registry. A separate INI per test
window isolates font zoom, geometry, language/theme and dock placement; tests
may explicitly pass a shared INI to exercise real persisted preferences.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import QSettings
from app import MainWindow as ApplicationMainWindow


class MainWindow(ApplicationMainWindow):
    def __init__(self, settings=None):
        directory=None
        if settings is None:
            directory=TemporaryDirectory(prefix='sql-simulator-settings-')
            settings=QSettings(str(Path(directory.name)/'preferences.ini'),QSettings.Format.IniFormat)
            settings.setFallbacksEnabled(False)
        super().__init__(settings=settings)
        # Keep the temporary directory alive as long as the settings/window
        # exists. A test must never point at the real user profile.
        self._isolated_settings_directory=directory
