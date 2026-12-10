"""SF6 cookie updater: a small desktop app.

You log in to Buckler's Boot Camp yourself in a normal Chrome window. Once
you're on Buckler, the app reads the streetfighter.com cookies through
Chrome's local DevTools port, writes session_cookies.json, and updates the
SESSION_COOKIES repository secret with the GitHub CLI (gh).

Chrome runs with its own profile (~/.lafgc_sf6_tracker/chrome-profile), so
your everyday Chrome isn't touched and the login is remembered between runs.

Needs: Google Chrome and the GitHub CLI signed in (gh auth login).
Uses only the Python standard library.
"""

import base64
import json
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
import tkinter as tk
from tkinter import scrolledtext, ttk

REPO_ROOT = Path(__file__).resolve().parent.parent
COOKIES_FILE = REPO_ROOT / "session_cookies.json"
PROFILE_DIR = Path.home() / ".lafgc_sf6_tracker" / "chrome-profile"
DEBUG_PORT = 9333
DEVTOOLS = f"http://127.0.0.1:{DEBUG_PORT}"

LOGIN_URL = "https://www.streetfighter.com/6/buckler/auth/loginep?redirect_url=/"
BUCKLER_PREFIX = "https://www.streetfighter.com/6/buckler"
COOKIE_URLS = ["https://www.streetfighter.com/6/buckler/"]
REQUIRED_COOKIES = {"buckler_id", "buckler_r_id"}
SECRET_NAME = "SESSION_COOKIES"
LOGIN_TIMEOUT_SECONDS = 15 * 60

CHROME_PATHS = [
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]
GH_PATHS = [
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "GitHub CLI/gh.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/GitHub CLI/gh.exe",
]

# Keep console windows from flashing up when running under pythonw.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class StepError(Exception):
    """A failure with a message meant for the user."""


# --- Helpers -----------------------------------------------------------------

def find_executable(name, candidates):
    found = shutil.which(name)
    if found:
        return found
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def devtools_get(path, method="GET"):
    req = urllib.request.Request(DEVTOOLS + path, method=method)
    with urllib.request.urlopen(req, timeout=3) as resp:
        return json.loads(resp.read().decode("utf-8"))


def devtools_up():
    try:
        devtools_get("/json/version")
        return True
    except OSError:
        return False


class MiniWebSocket:
    """Just enough of a WebSocket client to talk to Chrome's DevTools port."""

    def __init__(self, url, timeout=10):
        parts = urlparse(url)
        self.sock = socket.create_connection((parts.hostname, parts.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {parts.hostname}:{parts.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(handshake.encode())
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Chrome closed the DevTools connection.")
            response += chunk
        head, self.buffer = response.split(b"\r\n\r\n", 1)
        status_line = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status_line:
            raise ConnectionError(f"DevTools handshake failed: {status_line.decode(errors='replace')}")

    def _read(self, n):
        while len(self.buffer) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("Chrome closed the DevTools connection.")
            self.buffer += chunk
        data, self.buffer = self.buffer[:n], self.buffer[n:]
        return data

    def send(self, text):
        payload = text.encode()
        header = bytearray([0x81])  # final frame, text
        size = len(payload)
        if size < 126:
            header.append(0x80 | size)
        elif size < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", size)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", size)
        mask = os.urandom(4)  # clients must mask what they send
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv(self):
        message = b""
        while True:
            first, second = self._read(2)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if second & 0x80 else None
            data = self._read(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:
                raise ConnectionError("Chrome closed the DevTools connection.")
            if opcode in (0x9, 0xA):  # ping/pong
                continue
            message += data
            if first & 0x80:  # final fragment
                return message.decode("utf-8")

    def close(self):
        self.sock.close()


def cdp_call(ws_url, method, params=None):
    ws = MiniWebSocket(ws_url)
    try:
        ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                if "error" in msg:
                    raise StepError(f"Chrome refused {method}: {msg['error'].get('message')}")
                return msg.get("result", {})
    finally:
        ws.close()


def buckler_pages():
    """Open Chrome tabs that are on Buckler and past the login/platform pages."""
    pages = []
    for target in devtools_get("/json/list"):
        url = target.get("url", "")
        if (target.get("type") == "page" and url.startswith(BUCKLER_PREFIX)
                and "/auth/" not in url and target.get("webSocketDebuggerUrl")):
            pages.append(target)
    return pages


def to_selenium_cookie(c):
    """Convert a DevTools cookie to the shape scrape_cfn.py passes to add_cookie."""
    cookie = {
        "name": c["name"],
        "value": c["value"],
        "domain": c["domain"],
        "path": c.get("path", "/"),
        "secure": bool(c.get("secure")),
        "httpOnly": bool(c.get("httpOnly")),
    }
    if not c.get("session") and c.get("expires", -1) > 0:
        cookie["expiry"] = int(c["expires"])
    if c.get("sameSite") in ("Strict", "Lax", "None"):
        cookie["sameSite"] = c["sameSite"]
    return cookie


def repo_slug():
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=REPO_ROOT,
            capture_output=True, text=True, creationflags=NO_WINDOW,
        ).stdout.strip()
    except OSError:
        url = ""
    match = re.search(r"github\.com[:/](.+?/.+?)(?:\.git)?$", url)
    return match.group(1) if match else "jordanx8/LAFGC_SF6_Tracker"


# --- The app -----------------------------------------------------------------

class CookieUpdaterApp:
    def __init__(self, root):
        self.root = root
        self.messages = queue.Queue()
        self.worker = None
        self.grab_now = threading.Event()

        root.title("SF6 Cookie Updater")
        root.geometry("620x420")
        root.minsize(480, 320)

        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text=("1. Click Start. A Chrome window opens on the Buckler login.\n"
                  "2. Log in (and pick your platform if asked).\n"
                  "3. When Buckler's home page loads, the cookies are saved and\n"
                  "    the GitHub secret is updated automatically."),
            justify="left",
        ).pack(anchor="w")

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 6))
        self.start_btn = ttk.Button(buttons, text="Start", command=self.start)
        self.start_btn.pack(side="left")
        self.grab_btn = ttk.Button(buttons, text="I'm logged in, grab cookies now",
                                   command=self.grab_now.set, state="disabled")
        self.grab_btn.pack(side="left", padx=8)
        self.close_chrome = tk.BooleanVar(value=True)
        ttk.Checkbutton(buttons, text="Close Chrome when done",
                        variable=self.close_chrome).pack(side="right")

        self.log_box = scrolledtext.ScrolledText(frame, height=14, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True)

        self.root.after(100, self.drain_messages)
        self.log(f"Repository: {repo_slug()}")

    # Thread-safe logging: the worker queues messages, the Tk loop shows them.
    def log(self, text):
        self.messages.put(("log", text))

    def drain_messages(self):
        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                stamp = datetime.now().strftime("%H:%M:%S")
                self.log_box.configure(state="normal")
                self.log_box.insert("end", f"[{stamp}] {payload}\n")
                self.log_box.see("end")
                self.log_box.configure(state="disabled")
            elif kind == "done":
                self.start_btn.configure(state="normal")
                self.grab_btn.configure(state="disabled")
        self.root.after(100, self.drain_messages)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self.grab_now.clear()
        self.start_btn.configure(state="disabled")
        self.grab_btn.configure(state="normal")
        self.worker = threading.Thread(target=self.run, daemon=True)
        self.worker.start()

    def run(self):
        try:
            self.update_cookies()
        except StepError as e:
            self.log(f"Stopped: {e}")
        except Exception as e:  # keep the window usable whatever happens
            self.log(f"Unexpected error: {type(e).__name__}: {e}")
        finally:
            self.messages.put(("done", None))

    # --- Steps ---

    def update_cookies(self):
        gh =find_executable("gh", GH_PATHS)
        if not gh:
            raise StepError("GitHub CLI not found. Install it with: winget install GitHub.cli, then run: gh auth login")
        self.check_gh_auth(gh)

        self.open_login()
        cookies = self.wait_for_login()

        COOKIES_FILE.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
        self.log(f"Saved {len(cookies)} cookies to {COOKIES_FILE.name}.")

        self.push_secret(gh, cookies)

        if self.close_chrome.get():
            self.shutdown_chrome()
        self.log("All done. The scraper will use the new cookies on its next run.")

    def check_gh_auth(self, gh):
        result = subprocess.run([gh, "auth", "status"], capture_output=True, text=True,
                                creationflags=NO_WINDOW)
        if result.returncode != 0:
            raise StepError("GitHub CLI isn't signed in. Open a terminal and run: gh auth login")
        self.log("GitHub CLI is signed in.")

    def open_login(self):
        if devtools_up():
            self.log("Chrome is already open; opening the login page in a new tab.")
            devtools_get("/json/new?" + LOGIN_URL, method="PUT")
            return

        chrome = find_executable("chrome", CHROME_PATHS)
        if not chrome:
            raise StepError("Google Chrome not found.")
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([
            chrome,
            f"--user-data-dir={PROFILE_DIR}",
            f"--remote-debugging-port={DEBUG_PORT}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            LOGIN_URL,
        ])
        for _ in range(40):
            if devtools_up():
                self.log("Chrome opened. Log in to Buckler in that window.")
                return
            time.sleep(0.5)
        raise StepError(
            "Chrome opened but its DevTools port didn't respond. Close every Chrome "
            "window that uses the updater profile and try again.")

    def read_cookies(self, page):
        result = cdp_call(page["webSocketDebuggerUrl"], "Network.getCookies", {"urls": COOKIE_URLS})
        return [to_selenium_cookie(c) for c in result.get("cookies", [])]

    def wait_for_login(self):
        deadline = time.time() + LOGIN_TIMEOUT_SECONDS
        last_note = 0.0
        while time.time() < deadline:
            manual = self.grab_now.is_set()
            self.grab_now.clear()
            try:
                pages = buckler_pages()
            except OSError:
                raise StepError("Chrome was closed before the login finished.")

            if pages:
                cookies = self.read_cookies(pages[0])
                missing = REQUIRED_COOKIES - {c["name"] for c in cookies}
                if not missing:
                    self.log("Login detected.")
                    self.describe_expiry(cookies)
                    return cookies
                if manual:
                    self.log(f"Still missing {', '.join(sorted(missing))}. Finish logging in first.")
            elif manual:
                self.log("No Buckler tab past the login page yet. Finish logging in first.")

            if time.time() - last_note > 60:
                self.log("Waiting for you to finish logging in...")
                last_note = time.time()
            time.sleep(2)
        raise StepError("Timed out after 15 minutes waiting for the login.")

    def describe_expiry(self, cookies):
        for c in cookies:
            if c["name"] == "buckler_id" and "expiry" in c:
                until = datetime.fromtimestamp(c["expiry"]).strftime("%Y-%m-%d")
                self.log(f"Session cookie is valid until about {until}.")

    def push_secret(self, gh, cookies):
        repo = repo_slug()
        self.log(f"Updating the {SECRET_NAME} secret on {repo}...")
        result = subprocess.run(
            [gh, "secret", "set", SECRET_NAME, "--repo", repo],
            input=json.dumps(cookies), capture_output=True, text=True,
            cwd=REPO_ROOT, creationflags=NO_WINDOW,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise StepError(f"gh couldn't set the secret: {detail}")
        self.log("GitHub secret updated.")

    def shutdown_chrome(self):
        self.log("Closing the Chrome window.")
        try:
            browser_ws = devtools_get("/json/version")["webSocketDebuggerUrl"]
            cdp_call(browser_ws, "Browser.close")
        except Exception:
            # Chrome often drops the connection as it closes; that's fine.
            pass


def main():
    root = tk.Tk()
    icon = Path(__file__).with_suffix(".ico")
    if icon.is_file():
        root.iconbitmap(default=str(icon))
    CookieUpdaterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
