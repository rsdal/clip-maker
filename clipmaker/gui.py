import json
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .dependencies import child_environment, install_message, missing_packages
from .paths import PACKAGE_ROOT, STATE_FOLDER

SETTINGS_FOLDER = STATE_FOLDER
SETTINGS_PATH = SETTINGS_FOLDER / "settings.json"
RUN_LOG_PATH = SETTINGS_FOLDER / "last-run.log"
RECORDING_TYPES = [("Video", "*.mp4 *.mov *.mkv *.webm"), ("All files", "*.*")]
DEFAULT_CLIP_COUNT = 5
MAX_CLIP_COUNT = 50
LOG_LINES_VISIBLE = 14
REVIEW_MARKER = "review page:"
POLL_MILLISECONDS = 100


class ClipMakerWindow:
    def __init__(self, root: tk.Tk, extra_arguments: list[str] | None = None):
        self._root = root
        self._extra_arguments = extra_arguments or []
        self._process: subprocess.Popen | None = None
        self._output: queue.Queue = queue.Queue()
        self._settings = _load_settings()
        self._build_widgets()

    def _build_widgets(self) -> None:
        self._root.title("Clip Maker")
        self._root.protocol("WM_DELETE_WINDOW", self._close)
        self._root.columnconfigure(1, weight=1)
        self._recording = tk.StringVar(value=self._settings.get("lastRecording", ""))
        self._game = tk.StringVar(value=self._settings.get("gameProfile", ""))
        self._count = tk.IntVar(value=self._settings.get("count", DEFAULT_CLIP_COUNT))
        self._add_picker_row(0, "Recording", self._recording, self._browse_recording)
        self._add_picker_row(1, "Game profile", self._game, self._browse_game)
        self._add_count_row(2)
        self._add_buttons_row(3)
        self._add_log(4)

    def _add_picker_row(self, row: int, text: str, variable: tk.StringVar, command) -> None:
        ttk.Label(self._root, text=text).grid(row=row, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(self._root, textvariable=variable, width=70).grid(row=row, column=1, sticky="ew")
        ttk.Button(self._root, text="Browse...", command=command).grid(row=row, column=2, padx=8)

    def _add_count_row(self, row: int) -> None:
        ttk.Label(self._root, text="Clips to make").grid(row=row, column=0, sticky="w", padx=8)
        ttk.Spinbox(self._root, from_=1, to=MAX_CLIP_COUNT, textvariable=self._count,
                    width=6).grid(row=row, column=1, sticky="w")

    def _add_buttons_row(self, row: int) -> None:
        frame = ttk.Frame(self._root)
        frame.grid(row=row, column=0, columnspan=3, sticky="w", padx=8, pady=8)
        self._make_button = ttk.Button(frame, text="Make clips", command=self._start)
        self._make_button.pack(side="left")
        self._pick_button = ttk.Button(frame, text="Pick shots...", command=self._start_picking)
        self._pick_button.pack(side="left", padx=(8, 0))
        self._stop_button = ttk.Button(frame, text="Stop", command=self._stop, state="disabled")
        self._stop_button.pack(side="left", padx=8)
        self._status = ttk.Label(frame, text="")
        self._status.pack(side="left", padx=8)

    def _add_log(self, row: int) -> None:
        self._log = tk.Text(self._root, height=LOG_LINES_VISIBLE, state="disabled", wrap="word")
        self._log.grid(row=row, column=0, columnspan=3, sticky="nsew", padx=8, pady=(0, 8))
        self._root.rowconfigure(row, weight=1)

    def _browse_recording(self) -> None:
        start = Path(self._recording.get()).parent if self._recording.get() else None
        chosen = filedialog.askopenfilename(
            title="Pick the session recording", filetypes=RECORDING_TYPES,
            initialdir=str(start) if start and start.exists() else None)
        if chosen:
            self._recording.set(chosen)

    def _browse_game(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Pick the game's game.json", filetypes=[("game.json", "*.json")])
        if chosen:
            self._game.set(chosen)

    def _start(self) -> None:
        count_arguments = ["--count", str(self._count.get())]
        self._launch("make", count_arguments, f"Making {self._count.get()} clips...\n")

    def _start_picking(self) -> None:
        self._launch("pick", [], "Opening the shot picker...\n")

    def _launch(self, command_name: str, arguments: list[str], message: str) -> None:
        problem = self._validation_problem()
        if problem:
            messagebox.showwarning("Clip Maker", problem)
            return
        self._save_settings()
        self._set_running(True)
        command = self._command(command_name, arguments)
        RUN_LOG_PATH.write_text(f"{command}\n", encoding="utf-8")
        self._write_log(message)
        threading.Thread(target=self._run_process, args=(command,), daemon=True).start()
        self._poll_output()

    def _command(self, command_name: str, arguments: list[str]) -> list[str]:
        return [_python_executable(), "-u", "-m", "clipmaker", command_name, self._recording.get(),
                "--game", self._game.get(), *arguments, *self._extra_arguments]

    def _validation_problem(self) -> str:
        if not Path(self._recording.get()).is_file():
            return "Pick the recording file first."
        if not Path(self._game.get()).is_file():
            return "Pick the game's game.json first."
        return ""

    def _run_process(self, command: list[str]) -> None:
        try:
            self._process = subprocess.Popen(
                command, cwd=PACKAGE_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=child_environment(),
                creationflags=subprocess.CREATE_NO_WINDOW)
            for line in self._process.stdout:
                self._output.put(line)
            self._output.put(self._process.wait())
        except OSError as error:
            self._output.put(f"Could not start: {error}\n")
            self._output.put(-1)

    def _poll_output(self) -> None:
        while not self._output.empty():
            item = self._output.get()
            if isinstance(item, int):
                self._on_finished(item)
                return
            self._on_line(item)
        self._root.after(POLL_MILLISECONDS, self._poll_output)

    def _on_line(self, line: str) -> None:
        self._write_log(line)
        if REVIEW_MARKER in line:
            self._status.config(text="The page is open in your browser. Close this window when done.")

    def _on_finished(self, code: int) -> None:
        self._set_running(False)
        self._status.config(text="Finished." if code == 0 else f"Stopped (exit code {code}).")

    def _stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.kill()

    def _close(self) -> None:
        self._stop()
        self._root.destroy()

    def _set_running(self, running: bool) -> None:
        self._make_button.config(state="disabled" if running else "normal")
        self._pick_button.config(state="disabled" if running else "normal")
        self._stop_button.config(state="normal" if running else "disabled")

    def _write_log(self, text: str) -> None:
        with RUN_LOG_PATH.open("a", encoding="utf-8") as file:
            file.write(text)
        self._log.config(state="normal")
        self._log.insert("end", text)
        self._log.see("end")
        self._log.config(state="disabled")

    def _save_settings(self) -> None:
        settings = {"lastRecording": self._recording.get(), "gameProfile": self._game.get(),
                    "count": self._count.get()}
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def _load_settings() -> dict:
    if SETTINGS_PATH.is_file():
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    return {}


def _python_executable() -> str:
    executable = Path(sys.executable)
    windowed = executable.with_name("python.exe")
    return str(windowed if executable.name.lower() == "pythonw.exe" and windowed.exists() else executable)


def main() -> None:
    root = tk.Tk()
    missing = missing_packages()
    if missing:
        messagebox.showerror("Clip Maker", install_message(missing))
        return
    ClipMakerWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
