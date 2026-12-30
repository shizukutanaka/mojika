"""customtkinter desktop UI for Moji."""

from __future__ import annotations

import sys
import threading
import webbrowser
from pathlib import Path
from time import monotonic
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .config import AppConfig, load_config_detailed, payment_button_visible, save_config
from .formats import segments_to_txt
from .constants import APP_NAME, SUPPORTED_EXTENSIONS
from .i18n import LANGUAGE_NAMES, Translator, detect_system_language
from .media import MediaError, validate_input_file
from .pipeline import transcribe_media_file
from .pricing import cloud_equivalent_cost, format_cost_usd_jpy
from .transcriber import TranscriptionCancelled

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _DND_AVAILABLE = True
except Exception:  # pragma: no cover - depends on platform packaging
    DND_FILES = None
    TkinterDnD = None
    _DND_AVAILABLE = False


if _DND_AVAILABLE:
    class _BaseRoot(ctk.CTk, TkinterDnD.DnDWrapper):  # type: ignore[misc]
        pass
else:
    class _BaseRoot(ctk.CTk):
        pass


def resolve_initial_language(config: AppConfig) -> str:
    return config.language or detect_system_language()


def _format_elapsed(seconds: float) -> str:
    total_seconds = max(0, int(seconds))
    minutes, secs = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class MojiApp(_BaseRoot):
    def __init__(self):
        super().__init__()
        if _DND_AVAILABLE:
            try:
                self.TkdndVersion = TkinterDnD._require(self)  # type: ignore[union-attr]
            except Exception:
                pass

        config_result = load_config_detailed()
        self.config = config_result.config
        self.config_load_error = config_result.error
        self.translator = Translator(resolve_initial_language(self.config))
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.pending_files: list[Path] = []
        self.output_text = ""
        self._progress_clock_running = False
        self._progress_clock_job = None
        self._progress_started_at = None
        self._progress_fraction = 0.0
        self._progress_stage = "converting"
        self.language_names = dict(LANGUAGE_NAMES)
        self.language_codes = {value: key for key, value in self.language_names.items()}

        self.title(APP_NAME)
        self.geometry("760x620")
        self.minsize(620, 500)
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self._build_ui()
        self._apply_language()
        self._show_config_load_error()
        self._setup_dnd()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)
        self.title_label = ctk.CTkLabel(header, font=ctk.CTkFont(size=22, weight="bold"))
        self.title_label.grid(row=0, column=0, sticky="w", padx=12, pady=12)
        self.language_label = ctk.CTkLabel(header)
        self.language_label.grid(row=0, column=1, sticky="e", padx=(8, 4))
        self.language_menu = ctk.CTkOptionMenu(
            header,
            values=list(self.language_codes.keys()),
            command=self._on_language_change,
            width=140,
        )
        self.language_menu.set(self.language_names[self.translator.language])
        self.language_menu.grid(row=0, column=2, sticky="e", padx=(0, 12))

        self.drop_frame = ctk.CTkFrame(self, border_width=2, border_color=("gray65", "gray35"))
        self.drop_frame.grid(row=1, column=0, sticky="ew", padx=16, pady=8)
        self.drop_frame.grid_columnconfigure(0, weight=1)
        self.drop_label = ctk.CTkLabel(self.drop_frame, font=ctk.CTkFont(size=18, weight="bold"))
        self.drop_label.grid(row=0, column=0, padx=16, pady=(24, 4))
        self.drop_subtitle = ctk.CTkLabel(self.drop_frame, text_color=("gray30", "gray70"))
        self.drop_subtitle.grid(row=1, column=0, padx=16, pady=(0, 12))
        self.open_button = ctk.CTkButton(self.drop_frame, command=self._choose_file)
        self.open_button.grid(row=2, column=0, padx=16, pady=(0, 22))

        middle = ctk.CTkFrame(self)
        middle.grid(row=2, column=0, sticky="nsew", padx=16, pady=8)
        middle.grid_columnconfigure(0, weight=1)
        middle.grid_rowconfigure(2, weight=1)

        self.progress_label = ctk.CTkLabel(middle, anchor="w")
        self.progress_label.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 4))
        self.cancel_button = ctk.CTkButton(middle, command=self._cancel, state="disabled", width=100)
        self.cancel_button.grid(row=0, column=1, padx=12, pady=(12, 4))
        self.progress = ctk.CTkProgressBar(middle)
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 10))
        self.progress.set(0)

        self.textbox = ctk.CTkTextbox(middle, wrap="word")
        self.textbox.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=12, pady=(0, 8))
        self.copy_button = ctk.CTkButton(middle, command=self._copy_text, state="disabled")
        self.copy_button.grid(row=3, column=0, columnspan=2, pady=(0, 12))

        self.success_frame = ctk.CTkFrame(self)
        self.success_frame.grid(row=3, column=0, sticky="ew", padx=16, pady=(8, 4))
        self.success_frame.grid_columnconfigure(0, weight=1)
        self.success_title = ctk.CTkLabel(self.success_frame, font=ctk.CTkFont(size=17, weight="bold"))
        self.success_title.grid(row=0, column=0, sticky="w", padx=12, pady=(12, 2))
        self.success_detail = ctk.CTkLabel(self.success_frame, anchor="w", justify="left", wraplength=680)
        self.success_detail.grid(row=1, column=0, sticky="ew", padx=12, pady=2)
        self.cost_label = ctk.CTkLabel(self.success_frame, anchor="w", justify="left", wraplength=680)
        self.cost_label.grid(row=2, column=0, sticky="ew", padx=12, pady=2)
        self.support_label = ctk.CTkLabel(self.success_frame, anchor="w", justify="left", wraplength=680)
        self.support_label.grid(row=3, column=0, sticky="ew", padx=12, pady=2)
        self.pay_button = ctk.CTkButton(self.success_frame, command=self._open_store)
        if payment_button_visible(self.config):
            self.pay_button.grid(row=4, column=0, sticky="w", padx=12, pady=(8, 12))
        self.success_frame.grid_remove()

        self.status_label = ctk.CTkLabel(self, anchor="w")
        self.status_label.grid(row=4, column=0, sticky="ew", padx=18, pady=(4, 12))

    def _setup_dnd(self) -> None:
        if not _DND_AVAILABLE:
            return
        try:
            for widget in (self, self.drop_frame):
                widget.drop_target_register(DND_FILES)
                widget.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            pass

    def _apply_language(self) -> None:
        t = self.translator.t
        self.title(t("app_title"))
        self.title_label.configure(text=t("app_title"))
        self.language_label.configure(text=t("language"))
        self.drop_label.configure(text=t("drop_prompt"))
        self.drop_subtitle.configure(text=t("drop_subtitle"))
        self.open_button.configure(text=t("open_file"))
        self.cancel_button.configure(text=t("cancel"))
        self.copy_button.configure(text=t("copy"))
        self.success_title.configure(text=t("success_title"))
        self.success_detail.configure(text=t("success_detail"))
        self.support_label.configure(text=t("support_prompt"))
        self.pay_button.configure(text=t("support_button"))
        if not self.worker or not self.worker.is_alive():
            self.status_label.configure(text=t("ready"))
            self.progress_label.configure(text="")
        elif getattr(self, "_progress_clock_running", False):
            self._render_progress_label()

    def _show_config_load_error(self) -> None:
        if self.config_load_error:
            self.status_label.configure(text=self.translator.t("error", message=self.config_load_error))

    def _on_language_change(self, display_name: str) -> None:
        code = self.language_codes.get(display_name, "en")
        self.translator.set_language(code)
        self._apply_language()
        try:
            self.config = AppConfig(
                store_url=self.config.store_url,
                language=code,
                vad_filter=self.config.vad_filter,
                vad_threshold=self.config.vad_threshold,
            )
            save_config(self.config)
        except Exception as exc:
            self.status_label.configure(text=self.translator.t("error", message=str(exc)))

    def _on_drop(self, event) -> None:  # pragma: no cover - platform integration
        try:
            items = self.tk.splitlist(event.data)
        except Exception:
            items = str(event.data).split()
        if items:
            self._start_file(str(items[0]))

    def _choose_file(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        filename = filedialog.askopenfilename(filetypes=[("Audio/Video", patterns), ("All files", "*")])
        if filename:
            self._start_file(filename)

    def _start_file(self, filename: str) -> None:
        try:
            source = validate_input_file(filename)
        except MediaError as exc:
            key = str(exc)
            if key in ("missing_file", "invalid_file"):
                messagebox.showerror(APP_NAME, self.translator.t(key))
            else:
                messagebox.showerror(APP_NAME, self.translator.t("error", message=key))
            return

        if self.worker and self.worker.is_alive():
            # A transcription is already running (model loading counts).
            # Queue the file instead of silently discarding it; it starts
            # when the current job ends. Validation above still runs first,
            # so an unusable file gets its error dialog immediately.
            self.pending_files.append(source)
            return

        self._begin_transcription(source)

    def _begin_transcription(self, source: Path) -> None:
        self.cancel_event.clear()
        self.output_text = ""
        self.textbox.delete("1.0", "end")
        self.copy_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.success_frame.grid_remove()
        self.progress.set(0)
        self.status_label.configure(text=self.translator.t("transcribing"))
        self._start_progress_clock()

        self.worker = threading.Thread(target=self._run_transcription, args=(source,), daemon=True)
        self.worker.start()

    def _start_next_pending(self) -> None:
        # Called from the completion handlers: the previous job has ended
        # however it ended, so the oldest queued file (if any) starts now.
        if self.pending_files:
            self._begin_transcription(self.pending_files.pop(0))

    def _run_transcription(self, source: Path) -> None:
        try:
            result = transcribe_media_file(
                source,
                vad_filter=self.config.vad_filter,
                vad_threshold=self.config.vad_threshold,
                cancel_event=self.cancel_event,
                progress_callback=lambda fraction, stage: self.after(0, self._on_progress, fraction, stage),
            )
        except TranscriptionCancelled:
            self.after(0, self._on_cancelled)
        except Exception as exc:
            self.after(0, self._on_error, exc)
        else:
            self.after(0, self._on_success, result)

    def _start_progress_clock(self) -> None:
        self._stop_progress_clock()
        self._progress_clock_running = True
        self._progress_clock_job = None
        self._progress_started_at = monotonic()
        self._progress_fraction = 0.0
        self._progress_stage = "converting"
        self._render_progress_label()
        self._progress_clock_job = self.after(1000, self._tick_progress_clock)

    def _stop_progress_clock(self) -> None:
        self._progress_clock_running = False
        job = self._progress_clock_job
        self._progress_clock_job = None
        if job is not None:
            self.after_cancel(job)

    def _tick_progress_clock(self) -> None:
        if not self._progress_clock_running:
            return
        self._render_progress_label()
        self._progress_clock_job = self.after(1000, self._tick_progress_clock)

    def _render_progress_label(self) -> None:
        fraction = self._progress_fraction
        stage_text = self.translator.t(
            self._progress_stage if self._progress_stage in ("converting", "transcribing") else "transcribing"
        )
        percent = self.translator.t("progress_percent", percent=fraction * 100)
        elapsed = ""
        if self._progress_started_at is not None:
            elapsed = f" · {_format_elapsed(monotonic() - self._progress_started_at)}"
        self.progress_label.configure(text=f"{stage_text} {percent}{elapsed}")

    def _on_progress(self, fraction: float, stage: str) -> None:
        fraction = max(0.0, min(1.0, fraction))
        self._progress_fraction = fraction
        self._progress_stage = stage
        self.progress.set(fraction)
        self._render_progress_label()

    def _on_success(self, result) -> None:
        self._stop_progress_clock()
        transcript_text = segments_to_txt(result.transcript.segments)
        self.output_text = transcript_text
        self.textbox.delete("1.0", "end")
        self.textbox.insert("1.0", transcript_text)
        self.copy_button.configure(state="normal" if transcript_text else "disabled")
        self.open_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.progress.set(1)
        cost = cloud_equivalent_cost(result.transcript.duration_seconds)
        self.cost_label.configure(text=self.translator.t("cloud_value", cost=format_cost_usd_jpy(cost)))
        self.success_frame.grid()
        self.status_label.configure(text=self.translator.t("success_title"))
        self.progress_label.configure(text=self.translator.t("progress_percent", percent=100))
        self._start_next_pending()

    def _on_cancelled(self) -> None:
        self._stop_progress_clock()
        self.open_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.status_label.configure(text=self.translator.t("cancelled"))
        self.progress_label.configure(text="")
        self._start_next_pending()

    def _on_error(self, exc: Exception) -> None:
        self._stop_progress_clock()
        self.open_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.status_label.configure(text=self.translator.t("error", message=str(exc)))
        self.progress_label.configure(text="")
        self._start_next_pending()

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled")

    def _copy_text(self) -> None:
        if not self.output_text:
            return
        self.clipboard_clear()
        self.clipboard_append(self.output_text)
        self.status_label.configure(text=self.translator.t("copied"))

    def _open_store(self) -> None:
        if payment_button_visible(self.config):
            webbrowser.open(self.config.store_url, new=2)


def main(argv: list[str] | None = None) -> None:
    app = MojiApp()
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        # A media file passed on the command line (e.g. dropped onto the
        # packaged exe, or "Open with") starts transcription immediately,
        # through the same validation and error reporting as a chosen file.
        app.after(0, app._start_file, args[0])
    app.mainloop()
