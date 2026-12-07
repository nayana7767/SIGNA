"""Small Windows desktop controller for the local SIGNA application."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.error
import urllib.request


APP = Path(__file__).resolve().parent.parent
WEB_APP = APP / "web_app"
PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"


def edge_path() -> str | None:
    candidates = [
        shutil.which("msedge"),
        str(Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
            / "Microsoft/Edge/Application/msedge.exe"),
        str(Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            / "Microsoft/Edge/Application/msedge.exe"),
        str(Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft/Edge/Application/msedge.exe"),
    ]
    return next((item for item in candidates if item and Path(item).is_file()), None)


class DesktopController:
    def __init__(self, args):
        self.args = args
        self.root = tk.Tk()
        self.root.title("SIGNA Desktop")
        self.root.geometry("440x300")
        self.root.minsize(410, 280)
        self.root.configure(bg="#f5f7fa")
        self.events: queue.Queue = queue.Queue()
        self.server: subprocess.Popen | None = None
        self.server_log = None
        self.starting = False
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(150, self._drain_events)

    def _build_ui(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        outer = tk.Frame(self.root, bg="#f5f7fa", padx=24, pady=20)
        outer.pack(fill="both", expand=True)
        tk.Label(outer, text="SIGNA", font=("Segoe UI", 23, "bold"),
                 fg="#153b62", bg="#f5f7fa").pack(anchor="w")
        tk.Label(outer, text="Sign to conversation", font=("Segoe UI", 11),
                 fg="#536273", bg="#f5f7fa").pack(anchor="w", pady=(0, 16))
        self.status = tk.StringVar(value="Ready to start SIGNA")
        tk.Label(outer, textvariable=self.status, font=("Segoe UI", 10),
                 fg="#263648", bg="#e8eef5", anchor="w", padx=12, pady=10,
                 wraplength=360, justify="left").pack(fill="x", pady=(0, 14))
        buttons = tk.Frame(outer, bg="#f5f7fa")
        buttons.pack(fill="x")
        self.start_button = ttk.Button(buttons, text="Start SIGNA", command=self.start)
        self.start_button.pack(fill="x", pady=4)
        self.open_button = ttk.Button(buttons, text="Open SIGNA window", command=self.open_app,
                                      state="disabled")
        self.open_button.pack(fill="x", pady=4)
        self.stop_button = ttk.Button(buttons, text="Stop SIGNA service", command=self.stop,
                                      state="disabled")
        self.stop_button.pack(fill="x", pady=4)
        tk.Label(outer, text="Choose Laptop webcam or Wi-Fi camera inside SIGNA.",
                 font=("Segoe UI", 9), fg="#667587", bg="#f5f7fa").pack(anchor="w", pady=(12, 0))

    def start(self):
        if self.starting:
            return
        if self.server and self.server.poll() is None:
            self.open_app()
            return
        self.starting = True
        self.start_button.configure(state="disabled")
        self.status.set("Starting local recognition service… first startup can take a little while.")
        threading.Thread(target=self._start_service, daemon=True).start()

    def _start_service(self):
        python = self.args.project_dir / ".venv" / "Scripts" / "python.exe"
        script = WEB_APP / "run_webapp.py"
        if not python.is_file():
            self.events.put(("error", f"Python environment not found:\n{python}"))
            return
        log_path = Path(tempfile.gettempdir()) / "signa-desktop-service.log"
        try:
            self.server_log = log_path.open("ab")
            self.server = subprocess.Popen(
                [str(python), str(script), "--application-dir", str(self.args.application_dir),
                 "--project-dir", str(self.args.project_dir), "--host", "127.0.0.1",
                 "--port", str(PORT)],
                cwd=str(WEB_APP), stdin=subprocess.DEVNULL,
                stdout=self.server_log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            self.events.put(("error", f"Could not start SIGNA:\n{exc}"))
            return

        deadline = time.monotonic() + 150
        last_error = None
        while time.monotonic() < deadline:
            if self.server.poll() is not None:
                self.events.put(("error", "SIGNA could not start. Another service may already be using port 8765. "
                                "Close the older SIGNA server window and try again."))
                return
            try:
                with urllib.request.urlopen(URL + "api/health", timeout=2) as response:
                    health = json.loads(response.read().decode("utf-8"))
                if health.get("model_loaded") and "webcam" in health.get("camera_sources", []):
                    self.events.put(("ready", None))
                    return
                last_error = "An older SIGNA service is responding. Close it and retry."
            except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
                last_error = str(exc)
            time.sleep(.5)
        self.events.put(("error", "SIGNA is taking too long to start. "
                         f"Check the service log at {log_path}.\n{last_error or ''}"))

    def _drain_events(self):
        try:
            while True:
                kind, detail = self.events.get_nowait()
                self.starting = False
                self.start_button.configure(state="normal")
                if kind == "ready":
                    self.status.set("SIGNA is ready. Webcam and Wi-Fi camera options are available.")
                    self.open_button.configure(state="normal")
                    self.stop_button.configure(state="normal")
                    self.open_app()
                else:
                    self.status.set(detail)
                    messagebox.showerror("SIGNA did not start", detail, parent=self.root)
        except queue.Empty:
            pass
        self.root.after(150, self._drain_events)

    def open_app(self):
        browser = edge_path()
        try:
            if browser:
                subprocess.Popen([browser, f"--app={URL}"], close_fds=True)
            else:
                os.startfile(URL)
            self.status.set("SIGNA window opened. Keep this desktop controller open while using it.")
        except Exception as exc:
            messagebox.showerror("Could not open SIGNA", str(exc), parent=self.root)

    def stop(self):
        if self.server and self.server.poll() is None:
            self.server.terminate()
            try:
                self.server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait(timeout=3)
        self.server = None
        if self.server_log:
            self.server_log.close()
            self.server_log = None
        self.status.set("SIGNA service stopped")
        self.open_button.configure(state="disabled")
        self.stop_button.configure(state="disabled")
        self.start_button.configure(state="normal")

    def close(self):
        if self.server and self.server.poll() is None:
            if not messagebox.askyesno("Close SIGNA Desktop", "Stop SIGNA and close its desktop window?",
                                       parent=self.root):
                return
            self.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-dir", type=Path, default=APP)
    project_env=os.environ.get("SIGNA_PROJECT_DIR")
    project_candidates=(Path.home()/"OneDrive"/"Desktop"/"ISL_Project",Path.home()/"Desktop"/"ISL_Project")
    project_default=Path(project_env).expanduser() if project_env else next((p for p in project_candidates if p.is_dir()),project_candidates[0])
    parser.add_argument("--project-dir", type=Path, default=project_default)
    args = parser.parse_args()
    DesktopController(args).run()


if __name__ == "__main__":
    main()
