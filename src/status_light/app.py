import json
import math
import os
import queue
import socket
import sys
import threading
import time
import tkinter as tk
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

PORT = 19980
WINDOW_SIZE = 100
TRANSITION_S = 0.3
PID_FILE = Path.home() / ".status_light" / "pid"

MODE_COLORS: dict[str, tuple[int, int, int]] = {
    "thinking": (0x7C, 0x5C, 0xFC),
    "ai": (0x00, 0xBC, 0xD4),
    "busy": (0xFF, 0xC1, 0x07),
    "success": (0x4C, 0xAF, 0x50),
    "error": (0xF4, 0x43, 0x36),
    "alarm": (0xF4, 0x43, 0x36),
    "idle": (0x60, 0x7D, 0x8B),
    "off": (0x42, 0x42, 0x42),
}

MODE_LABELS: dict[str, str] = {
    "thinking": "思考中",
    "ai": "AI 生成",
    "busy": "执行中",
    "success": "成功",
    "error": "失败",
    "alarm": "警告",
    "idle": "空闲",
    "off": "关闭",
}

ANIM_MODES = {"thinking", "ai", "busy", "error", "alarm"}


def _rgb_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp(a: int, b: int, t: float) -> int:
    return round(a + (b - a) * max(0, min(1, t)))


def _multiply_color(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (round(color[0] * factor), round(color[1] * factor), round(color[2] * factor))


class StatusHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path == "/status":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            try:
                data = json.loads(body)
                mode = data.get("mode", "")
                if mode in MODE_COLORS:
                    self.server.app.push_mode(mode)  # type: ignore[attr-defined]
            except (json.JSONDecodeError, UnicodeDecodeError):
                pass
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if self.path == "/status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            app = self.server.app  # type: ignore[attr-defined]
            self.wfile.write(json.dumps({"mode": app.mode}).encode())
        elif self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass


class StatusLight:
    def __init__(self):
        self.mode = "idle"
        self.display_color = MODE_COLORS["idle"]
        self.target_color = MODE_COLORS["idle"]
        self.transition_from = MODE_COLORS["idle"]
        self.transition_start = 0.0
        self.anim_start = time.time()
        self.cmd_queue: queue.Queue[str] = queue.Queue()

        self.config_dir = Path.home() / ".status_light"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.config_dir / "config.json"

        self._build_ui()
        self._load_config()

    def _build_ui(self):
        self.root = tk.Tk()
        self.root.title("Status Light")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="black")

        # try transparent background for circular look; degrade gracefully
        try:
            self.root.wm_attributes("-transparentcolor", "black")
        except tk.TclError:
            pass

        self.canvas = tk.Canvas(
            self.root,
            width=WINDOW_SIZE,
            height=WINDOW_SIZE,
            bg="black",
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack()

        pad = 4
        self.light = self.canvas.create_oval(
            pad, pad, WINDOW_SIZE - pad, WINDOW_SIZE - pad,
            fill=_rgb_hex(*MODE_COLORS["idle"]),
            outline="",
        )
        self.label = self.canvas.create_text(
            WINDOW_SIZE // 2,
            WINDOW_SIZE - 16,
            text=MODE_LABELS["idle"],
            fill="#ffffff",
            font=("Microsoft YaHei", 9, "bold"),
        )

        # dragging
        self._drag_x = 0
        self._drag_y = 0
        self.canvas.bind("<Button-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.root.bind("<Button-3>", self._on_right_click)

        self._menu = tk.Menu(self.root, tearoff=0)
        for m, label in MODE_LABELS.items():
            self._menu.add_command(label=label, command=lambda m=m: self.push_mode(m))
        self._menu.add_separator()
        self._menu.add_command(label="退出", command=self._on_exit)

        self.root.protocol("WM_DELETE_WINDOW", self._on_exit)

    def _load_config(self):
        try:
            if self.config_path.exists():
                cfg = json.loads(self.config_path.read_text())
                x = int(cfg.get("x", 100))
                y = int(cfg.get("y", 100))
            else:
                x, y = 100, 100
        except Exception:
            x, y = 100, 100

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, min(x, screen_w - WINDOW_SIZE))
        y = max(0, min(y, screen_h - WINDOW_SIZE))
        self.root.geometry(f"{WINDOW_SIZE}x{WINDOW_SIZE}+{x}+{y}")

    def _save_config(self):
        geo = self.root.geometry()
        try:
            parts = geo.split("+")
            x = int(parts[1])
            y = int(parts[2])
        except (IndexError, ValueError):
            x, y = 100, 100
        self.config_path.write_text(json.dumps({"x": x, "y": y}))

    def _on_drag_start(self, event):
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _on_drag_move(self, event):
        self.root.geometry(
            f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}"
        )

    def _on_right_click(self, event):
        self._menu.post(event.x_root, event.y_root)

    def _on_exit(self):
        self._save_config()
        PID_FILE.unlink(missing_ok=True)
        self.root.destroy()
        sys.exit(0)

    def push_mode(self, mode: str):
        self.cmd_queue.put(mode)

    def _apply_mode(self, mode: str):
        if mode == self.mode:
            return
        self.mode = mode
        self.transition_from = self.display_color
        self.target_color = MODE_COLORS[mode]
        self.transition_start = time.time()
        self.anim_start = time.time()
        self.canvas.itemconfig(self.label, text=MODE_LABELS[mode])

    def _current_base_color(self) -> tuple[int, int, int]:
        """base color with transition interpolation applied."""
        t = (time.time() - self.transition_start) / TRANSITION_S
        if t >= 1.0:
            return self.target_color
        return (
            _lerp(self.transition_from[0], self.target_color[0], t),
            _lerp(self.transition_from[1], self.target_color[1], t),
            _lerp(self.transition_from[2], self.target_color[2], t),
        )

    def _apply_display_color(self, color: tuple[int, int, int]):
        self.display_color = color
        self.canvas.itemconfig(self.light, fill=_rgb_hex(*color))

    def animate(self):
        self._poll_queue()
        now = time.time()

        base = self._current_base_color()

        if self.mode == "thinking":
            self._anim_breathing(base, now, period=1.6, min_factor=0.25)
        elif self.mode == "ai":
            self._anim_breathing(base, now, period=2.5, min_factor=0.30)
        elif self.mode == "busy":
            self._anim_blink(base, now, period=1.0, min_factor=0.1)
        elif self.mode == "error":
            self._anim_blink(base, now, period=0.45, min_factor=0.05)
        elif self.mode == "alarm":
            self._anim_alarm(now)
        else:
            # idle / success / off — static
            self._apply_display_color(base)

        self.root.after(33, self.animate)

    def _anim_breathing(self, base, now, period, min_factor):
        phase = ((now - self.anim_start) % period) / period
        factor = min_factor + (1 - min_factor) * (0.5 + 0.5 * math.sin(phase * 2 * math.pi - math.pi / 2))
        self._apply_display_color(_multiply_color(base, factor))

    def _anim_blink(self, base, now, period, min_factor):
        phase = ((now - self.anim_start) % period) / period
        factor = 1.0 if phase < 0.5 else min_factor
        self._apply_display_color(_multiply_color(base, factor))

    def _anim_alarm(self, now):
        period = 0.52
        phase = ((now - self.anim_start) % period) / period
        t = (time.time() - self.transition_start) / TRANSITION_S

        red_base = MODE_COLORS["alarm"]
        yellow_base = MODE_COLORS["busy"]
        if t < 1.0:
            color = (
                _lerp(self.transition_from[0], red_base[0], t),
                _lerp(self.transition_from[1], red_base[1], t),
                _lerp(self.transition_from[2], red_base[2], t),
            )
        elif phase < 0.5:
            color = red_base
        else:
            color = yellow_base

        factor = 1.0
        if phase < 0.12:
            factor = phase / 0.12
        elif phase > 0.38 and phase < 0.5:
            factor = 1 - (phase - 0.38) / 0.12
        elif phase > 0.88:
            factor = 1 - (phase - 0.88) / 0.12
        elif phase >= 0.5 and phase < 0.62:
            factor = (phase - 0.5) / 0.12
        elif phase >= 0.62 and phase < 0.88:
            factor = 1.0

        self._apply_display_color(_multiply_color(color, factor))

    def _poll_queue(self):
        try:
            while True:
                mode = self.cmd_queue.get_nowait()
                self._apply_mode(mode)
        except queue.Empty:
            pass

    def run_http_server(self):
        server = HTTPServer(("127.0.0.1", PORT), StatusHandler)
        server.app = self  # type: ignore[attr-defined]
        server.serve_forever()

    def run(self):
        self._write_pid()
        t = threading.Thread(target=self.run_http_server, daemon=True)
        t.start()

        # initial paint
        self._apply_display_color(MODE_COLORS["idle"])
        self.root.after(50, self.animate)
        self.root.mainloop()

    def _write_pid(self):
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()))

    @staticmethod
    def _pid_alive() -> bool:
        try:
            pid = int(PID_FILE.read_text().strip())
        except (FileNotFoundError, ValueError):
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            PID_FILE.unlink(missing_ok=True)
            return False


def main():
    if StatusLight._pid_alive():
        print("状态灯已在运行中。如需重启，请先关闭现有窗口。")
        sys.exit(0)
    app = StatusLight()
    app.run()


if __name__ == "__main__":
    main()
