"""API keys for official data sources.

Keys live in user environment variables (set with `setx IRK_...`). A process started by an MCP
client may receive only a minimal environment, so on Windows any IRK_* key missing from the
process is read from the user's environment in the registry. Values are never logged.
"""
from __future__ import annotations

import os
import sys

KEYS = ("IRK_FRED_API_KEY", "IRK_BLS_API_KEY", "IRK_EIA_API_KEY", "IRK_CENSUS_API_KEY",
        "IRK_DART_API_KEY", "IRK_FINMIND_TOKEN", "IRK_SEC_IDENTITY")


def load_keys() -> dict[str, bool]:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                for name in KEYS:
                    if not os.environ.get(name):
                        try:
                            os.environ[name] = winreg.QueryValueEx(k, name)[0]
                        except FileNotFoundError:
                            pass
        except OSError:
            pass
    return {name: bool(os.environ.get(name)) for name in KEYS}
