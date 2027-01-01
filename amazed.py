import ctypes
import math
import os
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.filedialog as filedialog
from tkinter import messagebox
from urllib.parse import parse_qs, urlparse

import customtkinter as ctk
import psutil
import pyperclip


class AmazedApp(ctk.CTk):
    WINDOW_WIDTH = 720
    MAX_TIME_SECONDS = 2_147_483_647

    def __init__(self):
        if sys.platform == "win32":
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("amazed")

        super().__init__()
        # ============================================================
        # 1. CONFIGURACIÓN DE RUTAS PORTABLES
        # ============================================================
        if getattr(sys, "frozen", False):
            self.base_path = os.path.dirname(sys.executable)
        else:
            self.base_path = os.path.dirname(os.path.abspath(__file__))
        self.download_path = os.path.join(self.base_path, "downloads")
        self.ytdlp_path = os.path.join(self.base_path, "yt-dlp.exe")
        self.deno_path = os.path.join(self.base_path, "deno.exe")
        self.ffmpeg_path = os.path.join(self.base_path, "ffmpeg.exe")
        self.ffprobe_path = os.path.join(self.base_path, "ffprobe.exe")
        if getattr(sys, "frozen", False):
            self.icon_path = (
                os.path.join(sys._MEIPASS, "icono.ico")
                if hasattr(sys, "_MEIPASS")
                else os.path.join(self.base_path, "icono.ico")
            )
        else:
            self.icon_path = os.path.join(self.base_path, "assets", "icono.ico")
        os.makedirs(self.download_path, exist_ok=True)
        # ============================================================
        # 2. VARIABLES DE DESCARGA
        # ============================================================
        self.download_process = None
        self.downloading = False
        self.cancel_requested = False
        self.process_lock = threading.Lock()
        self.warning_shown = False
        self.warning_event = threading.Event()
        self.warning_decision = None
        self.warning_window = None
        self.suspended_processes = []
        self.monitor_stop_event = threading.Event()
        # ============================================================
        # 3. CONFIGURACIÓN DE VENTANA
        # ============================================================
        self.title("Amazed v2.2")
        self.geometry(f"{self.WINDOW_WIDTH}x1")
        self.resizable(False, False)
        if os.path.exists(self.icon_path):
            self.iconbitmap(self.icon_path)
        # One transparent frame owns the main-window layout.
        # It fills horizontally but keeps its natural content height.
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.content_frame.pack(fill="x", anchor="n")
        self.content_frame.grid_columnconfigure(0, weight=1)
        self.content_frame.grid_columnconfigure(1, weight=0)
        # ============================================================
        # FILA 0: URL + PASTE
        # ============================================================
        self.url_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        self.url_frame.grid(
            row=0, column=0, columnspan=2, padx=20, pady=(20, 10), sticky="ew"
        )
        self.url_frame.grid_columnconfigure(0, weight=1)
        self.url_frame.grid_columnconfigure(1, weight=0)
        self.url_entry = ctk.CTkEntry(
            self.url_frame, placeholder_text="Paste media URL here..."
        )
        self.url_entry.grid(row=0, column=0, padx=(0, 25), sticky="ew")
        self.paste_button = ctk.CTkButton(
            self.url_frame,
            text="Paste",
            width=100,
            command=self.paste_from_clipboard,
        )
        self.paste_button.grid(row=0, column=1)
        # ============================================================
        # FILA 1: OPCIONES + DOWNLOAD/CANCEL
        # ============================================================
        self.options = [
            "Audio Standard MP3",
            "Audio Best Quality",
            "Video MP4 Full HD",
            "Video Best Quality",
        ]
        self.option_menu = ctk.CTkOptionMenu(
            self.content_frame, values=self.options, width=200
        )
        self.option_menu.grid(row=1, column=0, padx=20, pady=10, sticky="w")
        self.download_button = ctk.CTkButton(
            self.content_frame,
            text="Download",
            width=100,
            command=self.run_thread,
        )
        self.download_button.grid(row=1, column=1, padx=20, pady=10, sticky="e")
        # ============================================================
        # FILA 2: PANEL FIJO DE INTERVALO
        # ============================================================
        self.range_container = ctk.CTkFrame(
            self.content_frame,
            corner_radius=10,
            border_width=1,
        )
        self.range_container.grid(
            row=2, column=0, columnspan=2, padx=20, pady=(8, 8), sticky="ew"
        )
        self.range_container.grid_columnconfigure(0, weight=1)
        # ============================================================
        # CONTENIDO DEL PANEL: CAMPOS DE INICIO Y FINAL
        # ============================================================
        self.start_time_var = tk.StringVar()
        self.end_time_var = tk.StringVar()
        self.range_frame = ctk.CTkFrame(self.range_container, fg_color="transparent")
        self.range_frame.grid_columnconfigure(0, weight=1)
        self.range_frame.grid_columnconfigure(1, weight=1)
        start_frame = ctk.CTkFrame(self.range_frame, fg_color="transparent")
        start_frame.grid(row=0, column=0, padx=(0, 10), sticky="ew")
        start_frame.grid_columnconfigure(0, weight=1)
        end_frame = ctk.CTkFrame(self.range_frame, fg_color="transparent")
        end_frame.grid(row=0, column=1, padx=(10, 0), sticky="ew")
        end_frame.grid_columnconfigure(0, weight=1)
        self.start_time_label = ctk.CTkLabel(
            start_frame,
            text="START TIME",
            anchor="w",
        )
        self.start_time_label.grid(row=0, column=0, pady=(0, 4), sticky="w")
        self.end_time_label = ctk.CTkLabel(end_frame, text="END TIME", anchor="w")
        self.end_time_label.grid(row=0, column=0, pady=(0, 4), sticky="w")
        validate_command = (
            self.register(self.validate_time_characters),
            "%P",
        )
        self.start_time_entry = ctk.CTkEntry(
            start_frame,
            textvariable=self.start_time_var,
            validate="key",
            validatecommand=validate_command,
        )
        self.start_time_entry.grid(row=1, column=0, sticky="ew")
        self.end_time_entry = ctk.CTkEntry(
            end_frame,
            textvariable=self.end_time_var,
            validate="key",
            validatecommand=validate_command,
        )
        self.end_time_entry.grid(row=1, column=0, sticky="ew")
        self.range_summary_label = ctk.CTkLabel(
            self.range_frame,
            text="Full media",
            text_color="gray",
            anchor="w",
        )
        self.range_summary_label.grid(
            row=2, column=0, columnspan=2, pady=(7, 0), sticky="w"
        )
        self.start_time_var.trace_add("write", self.update_range_summary)
        self.end_time_var.trace_add("write", self.update_range_summary)
        for entry in (self.start_time_entry, self.end_time_entry):
            entry.bind("<FocusIn>", self.select_time_entry)
            entry.bind("<FocusOut>", self.normalize_time_entry)
            entry.bind("<Escape>", self.clear_time_entry_focus)
            entry.bind("<Return>", self.handle_time_entry_return)
        # Keep the section permanently expanded for this layout test.
        self.range_frame.pack(fill="x", padx=16, pady=(8, 16))
        # ============================================================
        # FILA 4: RUTA DE DESCARGA
        # ============================================================
        self.folder_button = ctk.CTkButton(
            self.content_frame,
            text="Choose folder",
            width=130,
            command=self.choose_download_folder,
        )
        self.folder_button.grid(row=4, column=0, padx=20, pady=10, sticky="w")
        self.download_path_label = ctk.CTkLabel(
            self.content_frame,
            text=self.format_download_path(self.download_path),
            text_color="gray",
            width=300,
            anchor="e",
        )
        self.download_path_label.grid(row=4, column=1, padx=20, pady=10, sticky="e")
        self.download_path_label.bind("<Enter>", self.show_path_tooltip)
        self.download_path_label.bind("<Leave>", self.hide_path_tooltip)
        self.path_tooltip = None
        self.bind("<Configure>", self.hide_path_tooltip_on_window_change, add="+")
        self.bind("<FocusOut>", self.hide_path_tooltip_on_focus_loss, add="+")
        # ============================================================
        # FILA 5: ACTUALIZACIÓN Y VERSIÓN DE YT-DLP
        # ============================================================
        self.update_button = ctk.CTkButton(
            self.content_frame,
            text="Update yt-dlp",
            width=130,
            command=self.update_ytdlp,
        )
        self.update_button.grid(row=5, column=0, padx=20, pady=10, sticky="w")
        self.version_label = ctk.CTkLabel(
            self.content_frame, text="yt-dlp: checking...", text_color="gray"
        )
        self.version_label.grid(row=5, column=1, padx=20, pady=10, sticky="e")
        # ============================================================
        # FILA 6: DENO
        # ============================================================
        self.update_deno_button = ctk.CTkButton(
            self.content_frame,
            text="Update Deno",
            width=130,
            command=self.update_deno,
        )
        self.update_deno_button.grid(row=6, column=0, padx=20, pady=10, sticky="w")
        self.deno_version_label = ctk.CTkLabel(
            self.content_frame, text="Deno: checking...", text_color="gray"
        )
        self.deno_version_label.grid(row=6, column=1, padx=20, pady=10, sticky="e")
        # ============================================================
        # FILA 7: CRÉDITOS + STATUS
        # ============================================================
        self.credits_label = ctk.CTkLabel(
            self.content_frame,
            text="Desarrollado por Guillermo Yacob",
            font=("Arial", 10),
            text_color="gray50",
        )
        self.credits_label.grid(row=7, column=0, padx=20, pady=(2, 10), sticky="sw")
        self.status_label = ctk.CTkLabel(
            self.content_frame, text="Checking files...", text_color="gray"
        )
        self.status_label.grid(row=7, column=1, padx=20, pady=(2, 10), sticky="se")
        # ============================================================
        # COMPROBACIONES INICIALES
        # ============================================================
        self.check_required_files()
        self.get_ytdlp_version()
        self.get_deno_version()
        self.after_idle(self.adjust_window_height)

    # ================================================================
    # VALIDACIÓN Y CONVERSIÓN DE TIEMPOS
    # ================================================================

    def validate_time_characters(self, proposed):
        """Permite números y un único tipo de separador (: o .)."""
        if len(proposed) > 14:
            return False
        if any(char not in "0123456789:." for char in proposed):
            return False
        if ":" in proposed and "." in proposed:
            return False
        separator_count = proposed.count(":") + proposed.count(".")
        if separator_count > 2:
            return False
        if proposed.startswith((":", ".")):
            return False
        if "::" in proposed or ".." in proposed:
            return False
        return True

    @classmethod
    def parse_time_value(cls, value):
        """
        Convierte una entrada en segundos.
        Un componente: segundos.
        Dos componentes: minutos y segundos.
        Tres componentes: horas, minutos y segundos.
        Se acepta ':' o '.' como separador.
        Una entrada vacía devuelve None.
        """
        value = value.strip()
        if not value:
            return None
        if len(value) > 14:
            raise ValueError("The time value is too long.")
        if ":" in value and "." in value:
            raise ValueError("Use either ':' or '.', not both.")
        separator = ":" if ":" in value else "."
        parts = value.split(separator) if separator in value else [value]
        if not 1 <= len(parts) <= 3:
            raise ValueError("Use seconds, MM:SS or HH:MM:SS.")
        if any(not part or not part.isdigit() for part in parts):
            raise ValueError("Complete the time value.")
        if any(len(part) > 9 for part in parts):
            raise ValueError("A time component is too long.")
        numbers = [int(part) for part in parts]
        if len(numbers) == 1:
            total_seconds = numbers[0]
        elif len(numbers) == 2:
            minutes, seconds = numbers
            if seconds > 59:
                raise ValueError("Seconds must be between 0 and 59.")
            total_seconds = minutes * 60 + seconds
        else:
            hours, minutes, seconds = numbers
            if minutes > 59:
                raise ValueError("Minutes must be between 0 and 59.")
            if seconds > 59:
                raise ValueError("Seconds must be between 0 and 59.")
            total_seconds = hours * 3600 + minutes * 60 + seconds
        if total_seconds > cls.MAX_TIME_SECONDS:
            raise ValueError("The time value is too large.")
        return total_seconds

    @staticmethod
    def format_time_value(total_seconds):
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}"
        return f"{minutes}:{seconds:02d}"

    def update_range_summary(self, *_):
        start_text = self.start_time_var.get().strip()
        end_text = self.end_time_var.get().strip()
        if not start_text and not end_text:
            self.range_summary_label.configure(text="Full media", text_color="gray")
            return
        try:
            start_seconds = self.parse_time_value(start_text)
            end_seconds = self.parse_time_value(end_text)
        except ValueError:
            self.range_summary_label.configure(
                text="Complete the time value", text_color="gray"
            )
            return
        if start_seconds is None:
            self.range_summary_label.configure(
                text=f"From beginning to {self.format_time_value(end_seconds)}",
                text_color="gray",
            )
            return
        if end_seconds is None:
            self.range_summary_label.configure(
                text=f"From {self.format_time_value(start_seconds)} to end",
                text_color="gray",
            )
            return
        if end_seconds <= start_seconds:
            self.range_summary_label.configure(
                text="End time must be after start time",
                text_color="orange",
            )
            return
        self.range_summary_label.configure(
            text=(
                "Requested interval: "
                f"{self.format_time_value(start_seconds)} – "
                f"{self.format_time_value(end_seconds)}"
            ),
            text_color="gray",
        )

    def select_time_entry(self, event):
        entry = event.widget
        self.after_idle(lambda: entry.select_range(0, "end"))

    def normalize_time_variable(self, variable):
        """Rewrite a valid time value in its compact canonical format."""
        value = variable.get().strip()
        if not value:
            return
        try:
            seconds = self.parse_time_value(value)
        except ValueError:
            # Leave incomplete or invalid input visible for validation at download.
            return
        if seconds is not None:
            normalized = self.format_time_value(seconds)
            if variable.get() != normalized:
                variable.set(normalized)

    def normalize_time_entry(self, event):
        """Normalize a time field after it loses focus."""
        if event.widget is self.start_time_entry:
            self.normalize_time_variable(self.start_time_var)
        elif event.widget is self.end_time_entry:
            self.normalize_time_variable(self.end_time_var)

    @staticmethod
    def format_filename_time(total_seconds):
        """Format seconds compactly for a filename, e.g. 70 -> 1m10s."""
        if total_seconds == 0:
            return "0"

        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        parts = []
        if hours:
            parts.append(f"{hours}h")
        if minutes:
            parts.append(f"{minutes}m")
        if seconds:
            parts.append(f"{seconds}s")

        return "".join(parts)

    def build_section_filename_suffix(self, start_seconds, end_seconds):
        """Return an empty suffix for full media, otherwise [start-end]."""
        if start_seconds is None and end_seconds is None:
            return ""

        start_value = 0 if start_seconds is None else start_seconds
        start_text = self.format_filename_time(start_value)
        end_text = (
            "end" if end_seconds is None else self.format_filename_time(end_seconds)
        )
        return f" [{start_text}-{end_text}]"

    @staticmethod
    def classify_youtube_url(url):
        """Return 'playlist', 'video_playlist', or None for YouTube URLs."""
        try:
            parsed = urlparse(url)
            host = (parsed.hostname or "").lower()
            is_youtube = (
                host == "youtu.be"
                or host == "youtube.com"
                or host.endswith(".youtube.com")
                or host == "youtube-nocookie.com"
                or host.endswith(".youtube-nocookie.com")
            )
            if not is_youtube:
                return None

            query = parse_qs(parsed.query, keep_blank_values=True)
            has_playlist = any(value.strip() for value in query.get("list", []))
            if not has_playlist:
                return None

            path_parts = [part for part in parsed.path.split("/") if part]
            has_video = bool(query.get("v"))
            if host == "youtu.be" and path_parts:
                has_video = True
            if len(path_parts) >= 2 and path_parts[0] in {
                "shorts",
                "embed",
                "live",
                "v",
            }:
                has_video = True

            return "video_playlist" if has_video else "playlist"
        except (TypeError, ValueError):
            return None

    def confirm_playlist_mode(self, url, download_section):
        """Ask how to handle YouTube URLs that contain a playlist ID."""
        url_type = self.classify_youtube_url(url)
        if url_type is None:
            return None

        if url_type == "video_playlist":
            message = (
                "This YouTube link contains both an individual video and a playlist.\n\n"
                "Yes: Download the entire playlist.\n"
                "No: Download only the linked video.\n"
                "Cancel: Cancel this download."
            )
            if download_section is not None:
                message += (
                    "\n\nThe selected time interval will be applied "
                    "separately to every video if you choose the playlist."
                )

            answer = messagebox.askyesnocancel("YouTube playlist detected", message)
            if answer is None:
                return "cancel"
            return "playlist" if answer else "video"

        # A playlist-only URL is unambiguous. Warn only when a time range
        # is active, since that interval will be repeated for every entry.
        if download_section is not None:
            confirmed = messagebox.askokcancel(
                "YouTube playlist detected",
                "This URL points to a YouTube playlist.\n\n"
                "The selected time interval will be applied separately "
                "to every video in the playlist.\n\n"
                "Continue?",
            )
            if not confirmed:
                return "cancel"

        return "playlist"

    def clear_time_entry_focus(self, event=None):
        self.focus_set()
        return "break"

    def handle_time_entry_return(self, event):
        if event.widget is self.start_time_entry:
            self.end_time_entry.focus_set()
            self.end_time_entry.select_range(0, "end")
        else:
            self.run_thread()
        return "break"

    def adjust_window_height(self):
        """Fit the window to its content while accounting for DPI scaling."""
        self.update_idletasks()
        # winfo_reqheight() returns the widget's scaled pixel height,
        # while CTk.geometry() expects an unscaled window dimension.
        # Convert between the two to avoid applying the DPI scale twice.
        window_scaling = ctk.ScalingTracker.get_window_scaling(self)
        content_height = self.content_frame.winfo_reqheight()
        window_height = math.ceil(content_height / window_scaling)
        self.geometry(f"{self.WINDOW_WIDTH}x{window_height}")

    # ================================================================
    # COMPROBAR ARCHIVOS
    # ================================================================

    def check_required_files(self):
        missing = []
        if not os.path.exists(self.ytdlp_path):
            missing.append("yt-dlp.exe")
        if not os.path.exists(self.ffmpeg_path):
            missing.append("ffmpeg.exe")
        if not os.path.exists(self.ffprobe_path):
            missing.append("ffprobe.exe")
        if not os.path.exists(self.deno_path):
            missing.append("deno.exe")
        if missing:
            self.status_label.configure(
                text=f"Missing: {', '.join(missing)}",
                text_color="red",
            )
            self.download_button.configure(state="disabled")
            self.update_button.configure(
                state="disabled" if "yt-dlp.exe" in missing else "normal"
            )
        else:
            self.status_label.configure(text="Ready", text_color="gray")

    # ================================================================
    # OBTENER VERSIÓN DE YT-DLP
    # ================================================================

    def get_ytdlp_version(self):
        if not os.path.exists(self.ytdlp_path):
            self.version_label.configure(text="yt-dlp: not found", text_color="red")
            return

        def process():
            try:
                result = subprocess.run(
                    [self.ytdlp_path, "--version"],
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                version = result.stdout.strip()
                if version:
                    self.after(
                        0,
                        lambda: self.version_label.configure(
                            text=f"yt-dlp: {version}", text_color="gray"
                        ),
                    )
                else:
                    self.after(
                        0,
                        lambda: self.version_label.configure(
                            text="yt-dlp: unknown", text_color="orange"
                        ),
                    )
            except Exception:
                self.after(
                    0,
                    lambda: self.version_label.configure(
                        text="yt-dlp: error", text_color="red"
                    ),
                )

        threading.Thread(target=process, daemon=True).start()

    # ================================================================
    # ACTUALIZAR YT-DLP
    # ================================================================

    def update_ytdlp(self):
        if self.downloading:
            messagebox.showwarning(
                "Download in progress",
                "Please wait until the current download has finished.",
            )
            return
        if not os.path.exists(self.ytdlp_path):
            messagebox.showerror("Error", "yt-dlp.exe was not found.")
            return
        self.update_button.configure(state="disabled", text="Updating...")

        def process():
            try:
                old_result = subprocess.run(
                    [self.ytdlp_path, "--version"],
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                old_version = old_result.stdout.strip()
                update_result = subprocess.run(
                    [self.ytdlp_path, "--update-to", "nightly"],
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                if update_result.returncode != 0:
                    details = (
                        update_result.stderr.strip()
                        or update_result.stdout.strip()
                        or "Unknown error."
                    )
                    raise RuntimeError(details)
                new_result = subprocess.run(
                    [self.ytdlp_path, "--version"],
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                new_version = new_result.stdout.strip()
                if not new_version:
                    raise RuntimeError("Could not determine the new yt-dlp version.")
                self.after(
                    0,
                    lambda: self.version_label.configure(
                        text=f"yt-dlp: {new_version}", text_color="gray"
                    ),
                )
                if old_version == new_version:
                    message = f"yt-dlp is already up to date.\n\nVersion: {new_version}"
                else:
                    message = (
                        "yt-dlp was updated successfully.\n\n"
                        f"Previous version: {old_version}\n"
                        f"New version: {new_version}"
                    )
                self.after(
                    0,
                    lambda: messagebox.showinfo("yt-dlp update", message),
                )
            except Exception as error:
                error_message = str(error)
                self.after(
                    0,
                    lambda msg=error_message: messagebox.showerror(
                        "Update error", f"Could not update.\n\n{msg}"
                    ),
                )
            finally:
                self.after(
                    0,
                    lambda: self.update_button.configure(
                        state="normal", text="Update yt-dlp"
                    ),
                )

        threading.Thread(target=process, daemon=True).start()

    # ================================================================
    # PORTAPAPELES
    # ================================================================

    def paste_from_clipboard(self):
        try:
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, pyperclip.paste())
        except Exception:
            pass

    # ================================================================
    # ELEGIR CARPETA DE DESCARGA
    # ================================================================

    def choose_download_folder(self):
        folder = filedialog.askdirectory(
            initialdir=self.download_path,
            title="Choose download folder",
        )
        if folder:
            self.download_path = folder
            self.update_download_path_label()

    # ================================================================
    # VISUALIZACIÓN DE LA RUTA DE DESCARGA
    # ================================================================

    def format_download_path(self, path, max_length=60):
        if len(path) <= max_length:
            return path
        return "..." + path[-(max_length - 3) :]

    def update_download_path_label(self):
        self.hide_path_tooltip()
        self.download_path_label.configure(
            text=self.format_download_path(self.download_path)
        )

    def show_path_tooltip(self, event=None):
        if self.path_tooltip is not None:
            return
        tooltip = ctk.CTkToplevel(self)
        self.path_tooltip = tooltip
        tooltip.overrideredirect(True)
        tooltip.transient(self)
        label = ctk.CTkLabel(
            tooltip,
            text=self.download_path,
            corner_radius=6,
            fg_color=("gray85", "gray20"),
            text_color=("black", "white"),
            padx=10,
            pady=6,
        )
        label.pack()
        x = self.download_path_label.winfo_rootx()
        y = (
            self.download_path_label.winfo_rooty()
            + self.download_path_label.winfo_height()
            + 4
        )
        tooltip.geometry(f"+{x}+{y}")

    def hide_path_tooltip_on_window_change(self, event=None):
        if event is None or event.widget is self:
            self.hide_path_tooltip()

    def hide_path_tooltip_on_focus_loss(self, event=None):
        if event is None or event.widget is self:
            self.hide_path_tooltip()

    def hide_path_tooltip(self, event=None):
        tooltip = self.path_tooltip
        self.path_tooltip = None
        if tooltip is not None:
            try:
                tooltip.destroy()
            except tk.TclError:
                pass

    # ================================================================
    # CAMBIAR DOWNLOAD -> CANCEL
    # ================================================================

    def set_download_button_cancel(self):
        self.download_button.configure(
            text="Cancel",
            fg_color="orange",
            hover_color="#CC8400",
            command=self.cancel_download,
        )

    # ================================================================
    # CAMBIAR CANCEL -> DOWNLOAD
    # ================================================================

    def set_download_button_download(self):
        self.download_button.configure(
            text="Download",
            fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"],
            hover_color=ctk.ThemeManager.theme["CTkButton"]["hover_color"],
            command=self.run_thread,
            state="normal",
        )

    # ================================================================
    # INICIAR DESCARGA
    # ================================================================

    def run_thread(self):
        if self.downloading:
            return

        # Normalize valid values even if Download is clicked before focus changes.
        self.normalize_time_variable(self.start_time_var)
        self.normalize_time_variable(self.end_time_var)

        url = self.url_entry.get().strip()
        if not url:
            self.status_label.configure(text="Insert URL", text_color="red")
            self.url_entry.focus_set()
            return

        try:
            start_seconds = self.parse_time_value(self.start_time_var.get())
        except ValueError as error:
            messagebox.showwarning("Invalid start time", str(error))
            self.start_time_entry.focus_set()
            self.start_time_entry.select_range(0, "end")
            return

        try:
            end_seconds = self.parse_time_value(self.end_time_var.get())
        except ValueError as error:
            messagebox.showwarning("Invalid end time", str(error))
            self.end_time_entry.focus_set()
            self.end_time_entry.select_range(0, "end")
            return

        effective_start = 0 if start_seconds is None else start_seconds
        if end_seconds is not None and end_seconds <= effective_start:
            messagebox.showwarning(
                "Invalid download section",
                "End time must be later than start time.",
            )
            self.end_time_entry.focus_set()
            self.end_time_entry.select_range(0, "end")
            return

        if start_seconds is None and end_seconds is None:
            download_section = None
        else:
            start_value = effective_start
            end_value = "inf" if end_seconds is None else end_seconds
            download_section = f"*{start_value}-{end_value}"

        # Resolve YouTube playlist URLs before starting the worker thread.
        playlist_mode = self.confirm_playlist_mode(url, download_section)
        if playlist_mode == "cancel":
            return

        filename_suffix = self.build_section_filename_suffix(start_seconds, end_seconds)
        choice = self.option_menu.get()
        download_path = self.download_path

        self.downloading = True
        self.cancel_requested = False
        self.warning_shown = False
        self.warning_event.clear()
        self.monitor_stop_event.clear()
        self.warning_decision = None
        self.set_download_button_cancel()

        threading.Thread(
            target=self.start_download,
            args=(
                url,
                choice,
                download_path,
                download_section,
                filename_suffix,
                playlist_mode,
                start_seconds,
            ),
            daemon=True,
        ).start()

    # ================================================================
    # DESCARGA
    # ================================================================

    def start_download(
        self,
        url,
        choice,
        download_path,
        download_section=None,
        filename_suffix="",
        playlist_mode=None,
        start_seconds=None,
    ):
        log_file = None
        log_path = os.path.join(self.base_path, "Amazed.log")
        process = None
        return_code = None
        # Keep playlist items distinct while leaving single-video filenames unchanged.
        # yt-dlp expands playlist_index only when it is available.
        output_template = "%(playlist_index&{} - |)s%(title)s"
        output_template += filename_suffix
        output_template += ".%(ext)s"

        cmd_base = [
            self.ytdlp_path,
            "--ffmpeg-location",
            self.base_path,
            "--js-runtimes",
            f"deno:{self.deno_path}",
            # Replace existing outputs and regenerate their postprocessed files.
            # This does not affect the in-process pause/resume warning below.
            "--force-overwrites",
        ]

        # A positive start must be earlier than the media duration.
        # Filter each item using the duration yt-dlp already extracted.
        # A strict comparison also rejects items whose completed metadata
        # has no duration, rather than passing an unsafe interval to FFmpeg.
        if start_seconds is not None and start_seconds > 0:
            cmd_base.extend(
                [
                    "--match-filters",
                    f"duration > {start_seconds}",
                ]
            )

        cmd_base.extend(
            [
                "-o",
                os.path.join(download_path, output_template),
            ]
        )

        if playlist_mode == "playlist":
            cmd_base.append("--yes-playlist")
        elif playlist_mode == "video":
            cmd_base.append("--no-playlist")
        # Add a section only when the user requests one.
        # The end is clamped by yt-dlp; the start is validated by the
        # duration filter above when it is a positive value.
        if download_section is not None:
            cmd_base.extend(["--download-sections", download_section])
        commands = {
            "Audio Standard MP3": cmd_base
            + [
                "-x",
                "--audio-format",
                "mp3",
                "--embed-metadata",
                "--embed-thumbnail",
                "--embed-chapters",
                "--sleep-requests",
                "1",
                "--sleep-interval",
                "5",
                "--max-sleep-interval",
                "15",
                url,
            ],
            "Audio Best Quality": cmd_base
            + [
                "-x",
                "--audio-format",
                "m4a",
                "--audio-quality",
                "0",
                "--embed-metadata",
                "--embed-thumbnail",
                "--embed-chapters",
                "--sleep-requests",
                "1",
                "--sleep-interval",
                "5",
                "--max-sleep-interval",
                "15",
                url,
            ],
            "Video MP4 Full HD": cmd_base
            + [
                "-f",
                "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
                "--embed-metadata",
                "--embed-thumbnail",
                "--embed-chapters",
                "--embed-subs",
                "--sub-langs",
                "es.*,en",
                "--sleep-requests",
                "1",
                "--sleep-interval",
                "5",
                "--max-sleep-interval",
                "15",
                url,
            ],
            "Video Best Quality": cmd_base
            + [
                "--embed-metadata",
                "--embed-thumbnail",
                "--embed-chapters",
                "--embed-subs",
                "--sub-langs",
                "es.*,en",
                "--sleep-requests",
                "1",
                "--sleep-interval",
                "5",
                "--max-sleep-interval",
                "15",
                url,
            ],
        }
        try:
            self.after(
                0,
                lambda: self.status_label.configure(
                    text="Downloading...", text_color="orange"
                ),
            )
            with self.process_lock:
                if not self.cancel_requested:
                    log_file = open(
                        log_path,
                        "w",
                        encoding="utf-8",
                        errors="replace",
                    )
                    process = subprocess.Popen(
                        commands[choice],
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        shell=False,
                        stdout=log_file,
                        stderr=subprocess.STDOUT,
                    )
                    self.download_process = process
            if process is not None:
                threading.Thread(
                    target=self.monitor_download_time,
                    daemon=True,
                ).start()
                return_code = process.wait()
        except Exception:
            pass
        finally:
            with self.process_lock:
                was_cancelled = self.cancel_requested
                if self.download_process is process:
                    self.download_process = None
                self.downloading = False
                self.monitor_stop_event.set()
                self.warning_event.set()
                self.warning_shown = False
            if log_file is not None:
                log_file.close()

            # Count items rejected by the duration filter and detect whether
            # any media download actually started. The log is already closed.
            skipped_by_duration = 0
            media_destinations = 0
            if start_seconds is not None and start_seconds > 0:
                filter_message = (
                    f"does not pass filter (duration > {start_seconds}), skipping"
                )
                try:
                    with open(
                        log_path, "r", encoding="utf-8", errors="replace"
                    ) as saved_log:
                        for line in saved_log:
                            if filter_message in line:
                                skipped_by_duration += 1
                            if "[download] Destination:" in line:
                                media_destinations += 1
                except OSError:
                    pass

            def finish_download():
                self.close_warning_window()
                if return_code == 0:
                    if skipped_by_duration and not media_destinations:
                        self.status_label.configure(
                            text=(
                                "No media matched the start time "
                                "(duration too short or unavailable)"
                            ),
                            text_color="orange",
                        )
                    elif skipped_by_duration:
                        self.status_label.configure(
                            text=f"Finished! ({skipped_by_duration} skipped)",
                            text_color="green",
                        )
                    else:
                        self.status_label.configure(
                            text="Finished!", text_color="green"
                        )
                elif was_cancelled:
                    self.status_label.configure(text="Cancelled", text_color="gray")
                else:
                    self.status_label.configure(text="Error", text_color="red")
                self.set_download_button_download()

            self.after(0, finish_download)

    # ================================================================
    # CONTROL DEL TIEMPO DE DESCARGA
    # ================================================================

    def monitor_download_time(self):
        interval = 120
        while not self.monitor_stop_event.wait(interval):
            if not self.downloading:
                return
            with self.process_lock:
                process = self.download_process
            if process is None or process.poll() is not None:
                return
            decision = self.show_long_download_warning()
            if decision == "pause_failed":
                interval = 60
                continue
            if decision != "continue":
                return
            interval = 300

    # ================================================================
    # PAUSAR / REANUDAR EL ÁRBOL DE PROCESOS
    # ================================================================

    def suspend_process_tree(self, pid):
        """Pause yt-dlp and its child processes, including FFmpeg."""
        suspended = []
        try:
            root = psutil.Process(pid)
            root.suspend()
            suspended.append(root)
            for child in root.children(recursive=True):
                try:
                    child.suspend()
                    suspended.append(child)
                except psutil.NoSuchProcess:
                    continue
            self.suspended_processes = suspended
            return True
        except (psutil.Error, OSError):
            for proc in reversed(suspended):
                try:
                    proc.resume()
                except psutil.Error:
                    pass
            self.suspended_processes = []
            return False

    def resume_process_tree(self):
        """Resume child processes first and yt-dlp last."""
        success = True
        for proc in reversed(self.suspended_processes):
            try:
                proc.resume()
            except psutil.NoSuchProcess:
                continue
            except psutil.Error:
                success = False
        if success:
            self.suspended_processes = []
        return success

    def show_long_download_warning(self):
        if self.warning_shown or not self.downloading:
            return None
        with self.process_lock:
            process = self.download_process
        if process is None or process.poll() is not None:
            return None
        if not self.suspend_process_tree(process.pid):
            self.warning_shown = False
            self.after(
                0,
                lambda: messagebox.showerror(
                    "Pause error",
                    "Amazed could not pause the download processes. "
                    "The download will continue.",
                ),
            )
            return "pause_failed"
        self.warning_shown = True
        self.warning_event.clear()
        self.warning_decision = None

        def create_warning_window():
            if not self.downloading or self.monitor_stop_event.is_set():
                if not self.resume_process_tree():
                    self.cancel_download()
                self.warning_event.set()
                return
            warning = ctk.CTkToplevel(self)
            self.warning_window = warning
            warning.title("Amazed - Long download")
            warning.iconbitmap(self.icon_path)
            warning.geometry("430x200")
            warning.resizable(False, False)
            warning.transient(self)
            warning.grab_set()
            label = ctk.CTkLabel(
                warning,
                text=("The download is still running.\n\nDo you want to continue?"),
                justify="center",
            )
            label.pack(padx=20, pady=(25, 15))
            button_frame = ctk.CTkFrame(warning, fg_color="transparent")
            button_frame.pack(pady=(15, 20))

            def continue_download():
                if not self.resume_process_tree():
                    self.warning_decision = "stop"
                    self.close_warning_window()
                    self.cancel_download()
                    self.warning_event.set()
                    messagebox.showerror(
                        "Resume error",
                        "Amazed could not resume all download processes. "
                        "The download will be cancelled.",
                    )
                    return
                self.warning_decision = "continue"
                self.close_warning_window()
                self.warning_event.set()

            def stop_download():
                self.warning_decision = "stop"
                self.close_warning_window()
                self.cancel_download()

            continue_button = ctk.CTkButton(
                button_frame,
                text="Continue",
                width=120,
                command=continue_download,
            )
            continue_button.grid(row=0, column=0, padx=10)
            stop_button = ctk.CTkButton(
                button_frame,
                text="Stop downloads",
                width=120,
                fg_color="orange",
                hover_color="#CC8400",
                command=stop_download,
            )
            stop_button.grid(row=0, column=1, padx=10)
            warning.protocol("WM_DELETE_WINDOW", lambda: None)

        self.after(0, create_warning_window)
        self.warning_event.wait()
        decision = self.warning_decision
        self.warning_shown = False
        return decision

    def close_warning_window(self):
        warning = self.warning_window
        if warning is None:
            return
        self.warning_window = None
        try:
            warning.grab_release()
        except Exception:
            pass
        try:
            warning.destroy()
        except Exception:
            pass

    # ================================================================
    # CANCELAR DESCARGA
    # ================================================================

    def cancel_download(self):
        with self.process_lock:
            if not self.downloading:
                return
            self.cancel_requested = True
            process = self.download_process
        self.status_label.configure(text="Cancelling...", text_color="orange")
        if process is not None:
            try:
                result = subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                if result.returncode != 0 and process.poll() is None:
                    process.kill()
            except Exception:
                try:
                    if process.poll() is None:
                        process.kill()
                except Exception:
                    pass
        self.warning_event.set()

    # ================================================================
    # OBTENER VERSIÓN DE DENO
    # ================================================================

    def get_deno_version(self):
        if not os.path.exists(self.deno_path):
            self.deno_version_label.configure(text="Deno: not found", text_color="red")
            return

        def process():
            try:
                result = subprocess.run(
                    [self.deno_path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                if result.returncode != 0:
                    raise RuntimeError(result.stderr.strip() or "Version check failed.")
                version = result.stdout.splitlines()[0].strip()
                self.after(
                    0,
                    lambda: self.deno_version_label.configure(
                        text=f"Deno: {version}", text_color="gray"
                    ),
                )
            except Exception:
                self.after(
                    0,
                    lambda: self.deno_version_label.configure(
                        text="Deno: error", text_color="red"
                    ),
                )

        threading.Thread(target=process, daemon=True).start()

    # ================================================================
    # ACTUALIZACIÓN DE DENO
    # ================================================================

    def update_deno(self):
        if self.downloading:
            messagebox.showwarning(
                "Download in progress",
                "Please wait until the current download has finished.",
            )
            return
        if not os.path.exists(self.deno_path):
            messagebox.showerror("Error", "deno.exe was not found.")
            return
        self.update_deno_button.configure(state="disabled", text="Updating...")

        def process():
            try:
                old_result = subprocess.run(
                    [self.deno_path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                old_version = (
                    old_result.stdout.splitlines()[0].strip()
                    if old_result.returncode == 0 and old_result.stdout.strip()
                    else "Unknown"
                )
                update_result = subprocess.run(
                    [self.deno_path, "upgrade"],
                    capture_output=True,
                    text=True,
                    timeout=180,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                if update_result.returncode != 0:
                    details = (
                        update_result.stderr.strip()
                        or update_result.stdout.strip()
                        or "Unknown error."
                    )
                    raise RuntimeError(details)
                new_result = subprocess.run(
                    [self.deno_path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    shell=False,
                )
                if new_result.returncode != 0 or not new_result.stdout.strip():
                    raise RuntimeError("Could not determine the new Deno version.")
                new_version = new_result.stdout.splitlines()[0].strip()
                self.after(
                    0,
                    lambda: self.deno_version_label.configure(
                        text=f"Deno: {new_version}", text_color="gray"
                    ),
                )
                if old_version == new_version:
                    message = f"Deno is already up to date.\n\nVersion: {new_version}"
                else:
                    message = (
                        "Deno update completed.\n\n"
                        f"Previous version: {old_version}\n"
                        f"New version: {new_version}"
                    )
                self.after(
                    0,
                    lambda: messagebox.showinfo("Deno update", message),
                )
            except Exception as error:
                error_message = str(error)
                self.after(
                    0,
                    lambda msg=error_message: messagebox.showerror(
                        "Update error", f"Could not update.\n\n{msg}"
                    ),
                )
            finally:
                self.after(
                    0,
                    lambda: self.update_deno_button.configure(
                        state="normal", text="Update Deno"
                    ),
                )

        threading.Thread(target=process, daemon=True).start()


# ====================================================================
# MAIN
# ====================================================================
if __name__ == "__main__":
    app = AmazedApp()
    app.mainloop()
