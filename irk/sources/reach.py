"""Agent Reach (github.com/Panniantong/Agent-Reach) as a fallback reader and a lead finder.

- read(): pages trafilatura cannot extract (JavaScript sites, PDFs such as investor letters
  and institutional reports). Agent Reach's web backend sends the URL to Jina Reader, a third
  party: only public URLs go through it.
- x_search(): posts from official accounts (companies, agencies, investors). A post is a
  lead, never evidence: it points at the filing or release that is then checked itself.
  Needs the user's own X login in Agent Reach's browser; without it only search snippets.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def _exe() -> str | None:
    return shutil.which("agent-reach") or (
        str(p) if (p := Path.home() / ".local" / "bin" / "agent-reach.exe").exists() else None)


def run(*args: str, timeout: int = 120) -> dict:
    exe = _exe()
    if not exe:
        return {"ok": False, "error": {"message": "agent-reach not installed"}}
    try:
        p = subprocess.run([exe, *args], capture_output=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        return json.loads(p.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        return {"ok": False, "error": {"message": f"agent-reach {args[0]}: {type(e).__name__}"}}


def read(url: str) -> str | None:
    j = run("read", url)
    items = j.get("items") or (j.get("result") or {}).get("items") or []
    text = "\n\n".join(i.get("text") or "" for i in items).strip()
    return text or None


def x_search(query: str, limit: int = 20) -> list[dict]:
    j = run("twitter", "search", query, "--limit", str(limit), timeout=60)
    return j.get("items") or (j.get("result") or {}).get("items") or []
