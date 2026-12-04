import io
import json
import math
import os
import queue
import sys
import threading
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk
import tkinter as tk
from typing import Any, Dict, List, Tuple

import map_generator
from PIL import ImageColor


APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"

ADVANCED_GROUPS: List[Tuple[str, List[Tuple[str, str, str]]]] = [
    (
        "Map tiles and cache",
        [
            ("tile_server_url", "Tile server URL", "text"),
            ("user_agent", "User agent", "text"),
            ("request_delay_sec", "Request delay (seconds)", "number"),
            ("cache_dir", "Cache folder", "text"),
            ("cache_ttl_days", "Cache lifetime (days)", "number"),
        ],
    ),
    (
        "Image output",
        [
            ("max_image_size_px", "Maximum image dimension (px)", "number"),
            ("antialias_scale", "Antialiasing scale", "number"),
            ("output_format", "Default output format", "format"),
            ("jpg_quality", "JPEG quality (0-100)", "number"),
        ],
    ),
    (
        "Route style",
        [
            ("route_color", "Route color", "color"),
            ("route_width", "Route width (px)", "number"),
            ("route_outline_color", "Route outline color", "color"),
            ("route_outline_width", "Route outline width (px)", "number"),
        ],
    ),
    (
        "Direction arrows",
        [
            ("arrows_per_km", "Arrows per kilometer", "number"),
            ("junction_arrow_offset_m", "Junction arrow offset (m)", "number"),
            ("near_miss_threshold_m", "Near-miss threshold (m)", "number"),
            ("arrow_color", "Arrow color", "color"),
            ("arrow_outline_color", "Arrow outline color", "color"),
        ],
    ),
    (
        "Kilometer markers",
        [
            ("km_marker_interval_km", "Marker interval (km)", "number"),
            ("km_marker_radius", "Marker radius (px)", "number"),
            ("km_marker_bg", "Marker background color", "color"),
            ("km_marker_border", "Marker border color", "color"),
            ("km_marker_border_width", "Marker border width (px)", "number"),
            ("km_marker_text", "Marker text color", "color"),
            ("km_font_size", "Marker font size (px)", "number"),
        ],
    ),
    (
        "Start and finish markers",
        [
            ("start_finish_merge_px", "Merge distance (px)", "number"),
            ("start_bg", "Start marker color", "color"),
            ("finish_bg", "Finish marker color", "color"),
            ("start_finish_merged_bg", "Merged marker color", "color"),
            ("badge_font_size", "Badge font size (px)", "number"),
        ],
    ),
]

BASIC_FIELDS: List[Tuple[str, str]] = [
    ("default_zoom", "Map zoom"),
    ("padding_px", "Map padding (px)"),
    ("default_arrow_size", "Arrow size (px)"),
]


class ScrollableFrame(ttk.Frame):
    def __init__(self, master: tk.Misc):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.content = ttk.Frame(self.canvas, padding=(18, 12))
        self.window_id = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.content.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._resize_content)
        self.canvas.bind("<MouseWheel>", self._scroll)

    def _update_scroll_region(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize_content(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _scroll(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class MapGeneratorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("GPX Route Map Generator")
        self.root.geometry("940x760")
        self.root.minsize(760, 620)

        try:
            self.config: Dict[str, Any] = map_generator.load_config(str(CONFIG_PATH))
        except (OSError, json.JSONDecodeError) as error:
            messagebox.showerror("Configuration error", f"Could not load config.json:\n\n{error}", parent=root)
            root.destroy()
            return
        if not isinstance(self.config, dict):
            messagebox.showerror(
                "Configuration error",
                "config.json must contain a JSON object of settings.",
                parent=root,
            )
            root.destroy()
            return

        try:
            (APP_DIR / "output").mkdir(parents=True, exist_ok=True)
        except OSError as error:
            messagebox.showerror(
                "Output folder error",
                f"Could not create the output folder:\n\n{error}",
                parent=root,
            )
            root.destroy()
            return

        missing_keys = [
            key
            for key, _, _ in sum((fields for _, fields in ADVANCED_GROUPS), [])
            + [(key, label, "number") for key, label in BASIC_FIELDS]
            if key not in self.config
        ]
        if missing_keys:
            messagebox.showerror(
                "Configuration error",
                "config.json is missing settings:\n\n" + ", ".join(missing_keys),
                parent=root,
            )
            root.destroy()
            return

        self.setting_vars = {
            key: tk.StringVar(value=str(self.config[key]))
            for group_fields in [fields for _, fields in ADVANCED_GROUPS]
            for key, _, _ in group_fields
        }
        self.setting_vars.update(
            {key: tk.StringVar(value=str(self.config[key])) for key, _ in BASIC_FIELDS}
        )
        self.gpx_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.status = tk.StringVar(value="Choose a GPX file to get started.")
        self.events: queue.Queue = queue.Queue()
        self.advanced_visible = False
        self.is_generating = False
        self._updating_output = False
        self.output_is_default = True

        self._build_ui()
        self.setting_vars["output_format"].trace_add("write", self._on_output_format_change)
        self.output_path.trace_add("write", self._on_output_path_edit)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        header = ttk.Frame(self.root, padding=(20, 16, 20, 8))
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="GPX Route Map Generator", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(
            header,
            text="Create a map image from a GPX track. Map tiles are downloaded from the configured server.",
        ).pack(anchor="w", pady=(4, 0))

        self.page = ScrollableFrame(self.root)
        self.page.grid(row=1, column=0, sticky="nsew")
        content = self.page.content
        content.columnconfigure(0, weight=1)

        file_group = ttk.LabelFrame(content, text="GPX file", padding=12)
        file_group.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        file_group.columnconfigure(0, weight=1)
        ttk.Entry(file_group, textvariable=self.gpx_path).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(file_group, text="Browse...", command=self._browse_gpx).grid(row=0, column=1)

        output_group = ttk.LabelFrame(content, text="Output image", padding=12)
        output_group.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        output_group.columnconfigure(0, weight=1)
        ttk.Entry(output_group, textvariable=self.output_path).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(output_group, text="Save as...", command=self._browse_output).grid(row=0, column=1)

        basic_group = ttk.LabelFrame(content, text="Basic settings", padding=12)
        basic_group.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        for column in range(len(BASIC_FIELDS)):
            basic_group.columnconfigure(column, weight=1)
        for column, (key, label) in enumerate(BASIC_FIELDS):
            field = ttk.Frame(basic_group)
            field.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 10, 0))
            ttk.Label(field, text=label).pack(anchor="w", pady=(0, 4))
            ttk.Entry(field, textvariable=self.setting_vars[key], width=14).pack(fill="x")

        self.advanced_button = ttk.Button(
            content, text="Show advanced settings  +", command=self._toggle_advanced
        )
        self.advanced_button.grid(row=3, column=0, sticky="w", pady=(0, 8))
        self.advanced_frame = ttk.Frame(content)
        self.advanced_frame.columnconfigure(0, weight=1)

        row = 0
        for title, fields in ADVANCED_GROUPS:
            group = ttk.LabelFrame(self.advanced_frame, text=title, padding=10)
            group.grid(row=row, column=0, sticky="ew", pady=(0, 9))
            group.columnconfigure(1, weight=1)
            for field_row, (key, label, field_type) in enumerate(fields):
                ttk.Label(group, text=label).grid(
                    row=field_row, column=0, sticky="w", padx=(0, 12), pady=4
                )
                self._create_setting_input(group, key, field_type, field_row)
            row += 1

        footer = ttk.Frame(self.root, padding=(20, 8, 20, 14))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.progress = ttk.Progressbar(footer, mode="indeterminate")
        self.progress.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        buttons = ttk.Frame(footer)
        buttons.grid(row=0, column=1, rowspan=2, sticky="e")
        self.save_button = ttk.Button(buttons, text="Save defaults", command=self._save_defaults)
        self.save_button.pack(side="left", padx=(0, 8))
        self.generate_button = ttk.Button(
            buttons, text="Generate map", command=self._generate_map, style="Accent.TButton"
        )
        self.generate_button.pack(side="left")

    def _create_setting_input(
        self, parent: ttk.LabelFrame, key: str, field_type: str, row: int
    ) -> None:
        variable = self.setting_vars[key]
        if field_type == "format":
            widget = ttk.Combobox(
                parent,
                textvariable=variable,
                values=("jpg", "png"),
                state="readonly",
                width=20,
            )
            widget.grid(row=row, column=1, sticky="ew", pady=3)
            return
        if field_type == "color":
            container = ttk.Frame(parent)
            container.grid(row=row, column=1, sticky="ew", pady=3)
            container.columnconfigure(0, weight=1)
            ttk.Entry(container, textvariable=variable).grid(row=0, column=0, sticky="ew", padx=(0, 6))
            label = next(
                field_label
                for group_fields in [fields for _, fields in ADVANCED_GROUPS]
                for field_key, field_label, _ in group_fields
                if field_key == key
            )
            ttk.Button(
                container,
                text="Choose...",
                command=lambda: self._choose_color(key, label),
            ).grid(row=0, column=1)
            return
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3)

    def _choose_color(self, key: str, label: str) -> None:
        selected = colorchooser.askcolor(
            color=self.setting_vars[key].get(),
            title=f"Choose {label.lower()}",
            parent=self.root,
        )
        if selected[1]:
            self.setting_vars[key].set(selected[1].upper())

    def _toggle_advanced(self) -> None:
        if self.advanced_visible:
            self.advanced_frame.grid_remove()
            self.advanced_button.configure(text="Show advanced settings  +")
        else:
            self.advanced_frame.grid(row=4, column=0, sticky="ew")
            self.advanced_button.configure(text="Hide advanced settings  -")
        self.advanced_visible = not self.advanced_visible

    def _browse_gpx(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Select a GPX file",
            filetypes=(("GPX files", "*.gpx"), ("All files", "*.*")),
        )
        if not selected:
            return
        self.gpx_path.set(selected)
        self._set_default_output(Path(selected))

    def _set_default_output(self, gpx_path: Path) -> None:
        extension = self.setting_vars["output_format"].get().lower().lstrip(".")
        self._updating_output = True
        self.output_is_default = True
        self.output_path.set(str(APP_DIR / "output" / f"{gpx_path.stem}.{extension}"))
        self._updating_output = False

    def _browse_output(self) -> None:
        current = Path(self.output_path.get()) if self.output_path.get().strip() else APP_DIR / "output"
        extension = self.setting_vars["output_format"].get().lower().lstrip(".")
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Choose output image",
            initialdir=str(current.parent),
            initialfile=current.name if current.suffix else "",
            defaultextension=f".{extension}",
            filetypes=(
                ("JPEG image", "*.jpg *.jpeg"),
                ("PNG image", "*.png"),
                ("All files", "*.*"),
            ),
        )
        if selected:
            self._updating_output = True
            self.output_path.set(selected)
            self.output_is_default = False
            self._updating_output = False

    def _on_output_path_edit(self, *_args: Any) -> None:
        if not self._updating_output:
            self.output_is_default = False

    def _on_output_format_change(self, *_args: Any) -> None:
        if self.output_is_default and self.gpx_path.get().strip():
            self._set_default_output(Path(self.gpx_path.get()))

    def _collect_config(self) -> Dict[str, Any]:
        updated = dict(self.config)
        numeric_minimums = {
            "default_zoom": 0,
            "padding_px": 0,
            "default_arrow_size": 1,
            "request_delay_sec": 0,
            "cache_ttl_days": 0,
            "max_image_size_px": 1,
            "antialias_scale": 1,
            "jpg_quality": 0,
            "route_width": 1,
            "route_outline_width": 0,
            "arrows_per_km": 0,
            "junction_arrow_offset_m": 0,
            "near_miss_threshold_m": 0,
            "km_marker_interval_km": 0,
            "km_marker_radius": 1,
            "km_marker_border_width": 0,
            "km_font_size": 1,
            "start_finish_merge_px": 0,
            "badge_font_size": 1,
        }
        for key, variable in self.setting_vars.items():
            raw_value = variable.get().strip()
            original = self.config[key]
            if isinstance(original, bool):
                raise ValueError(f"Unsupported setting type for '{key}'.")
            if isinstance(original, int):
                try:
                    value: Any = int(raw_value)
                except ValueError as error:
                    raise ValueError(f"{key} must be a whole number.") from error
            elif isinstance(original, float):
                try:
                    value = float(raw_value)
                except ValueError as error:
                    raise ValueError(f"{key} must be a number.") from error
                if not math.isfinite(value):
                    raise ValueError(f"{key} must be a finite number.")
            else:
                value = raw_value

            if key in numeric_minimums and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                raise ValueError(f"{key} must be a number.")
            if key in numeric_minimums and value < numeric_minimums[key]:
                raise ValueError(f"{key} must be at least {numeric_minimums[key]}.")
            if key == "default_zoom" and value > 22:
                raise ValueError("Map zoom must not exceed 22.")
            if key == "jpg_quality" and value > 100:
                raise ValueError("JPEG quality must be between 0 and 100.")
            if key == "output_format":
                if not isinstance(value, str) or value.lower() not in ("jpg", "png"):
                    raise ValueError("Default output format must be JPG or PNG.")
            if key.endswith("_color") or key.endswith("_bg") or key.endswith("_text") or key.endswith("_border"):
                if not isinstance(value, str):
                    raise ValueError(f"{key} must be a color value.")
                try:
                    ImageColor.getrgb(value)
                except (TypeError, ValueError) as error:
                    raise ValueError(f"{key} must be a valid color, such as #E52421.") from error
            if key in ("tile_server_url", "user_agent", "cache_dir") and not value:
                raise ValueError(f"{key} cannot be empty.")
            if key in ("tile_server_url", "user_agent", "cache_dir") and not isinstance(value, str):
                raise ValueError(f"{key} must be text.")
            updated[key] = value
        return updated

    def _write_config(self, updated: Dict[str, Any]) -> None:
        temporary_path = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        with temporary_path.open("w", encoding="utf-8") as config_file:
            json.dump(updated, config_file, indent=2, ensure_ascii=False)
            config_file.write("\n")
        os.replace(temporary_path, CONFIG_PATH)
        self.config = updated

    def _save_defaults(self) -> None:
        try:
            updated = self._collect_config()
            self._write_config(updated)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save settings", str(error), parent=self.root)
            return
        self.status.set(f"Settings saved to {CONFIG_PATH.name}.")

    def _generate_map(self) -> None:
        if self.is_generating:
            return
        gpx_text = self.gpx_path.get().strip()
        output_text = self.output_path.get().strip()
        if not gpx_text:
            messagebox.showerror("Missing GPX file", "Choose a GPX file first.", parent=self.root)
            return
        gpx_path = Path(gpx_text)
        if not gpx_path.is_absolute():
            gpx_path = APP_DIR / gpx_path
        if not gpx_path.is_file():
            messagebox.showerror("GPX file not found", f"File does not exist:\n\n{gpx_path}", parent=self.root)
            return
        if not output_text:
            messagebox.showerror("Missing output path", "Choose where to save the map image.", parent=self.root)
            return
        output_path = Path(output_text)
        if not output_path.is_absolute():
            output_path = APP_DIR / output_path
        if output_path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            messagebox.showerror(
                "Unsupported output format",
                "The output file must have a .jpg, .jpeg, or .png extension.",
                parent=self.root,
            )
            return
        if not output_path.parent.is_dir():
            messagebox.showerror(
                "Output folder not found",
                f"The selected output folder does not exist:\n\n{output_path.parent}",
                parent=self.root,
            )
            return
        if output_path.exists() and not messagebox.askyesno(
            "Overwrite image?",
            f"The file already exists:\n\n{output_path}\n\nDo you want to replace it?",
            parent=self.root,
        ):
            return

        try:
            config = self._collect_config()
            self._write_config(config)
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save settings", str(error), parent=self.root)
            return

        runtime_config = dict(config)
        cache_dir = Path(str(runtime_config["cache_dir"]))
        if not cache_dir.is_absolute():
            runtime_config["cache_dir"] = str(APP_DIR / cache_dir)

        self.is_generating = True
        self.generate_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.progress.start(12)
        self.status.set("Generating map... This may take a while while map tiles are downloaded.")
        worker = threading.Thread(
            target=self._generate_worker,
            args=(str(gpx_path), runtime_config, str(output_path)),
            daemon=True,
        )
        worker.start()
        self.root.after(100, self._check_generation)

    def _generate_worker(self, gpx_path: str, config: Dict[str, Any], output_path: str) -> None:
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                result = map_generator.generate_map(
                    gpx_path=gpx_path,
                    cfg=config,
                    output_path=output_path,
                )
            self.events.put(("success", result))
        except map_generator.ImageSizeLimitError as error:
            self.events.put(("size_limit", error))
        except ValueError as error:
            message = str(error)
            if message == "Plik GPX zawiera za mało punktów do wyrysowania trasy.":
                message = "The GPX file contains too few points to draw a route."
            self.events.put(("error", message))
        except Exception as error:
            self.events.put(("error", f"{type(error).__name__}: {error}"))

    def _check_generation(self) -> None:
        try:
            event, result = self.events.get_nowait()
        except queue.Empty:
            if self.is_generating:
                self.root.after(100, self._check_generation)
            return

        self.is_generating = False
        self.progress.stop()
        self.generate_button.configure(state="normal")
        self.save_button.configure(state="normal")

        if event == "success":
            self.status.set(f"Map saved: {result}")
            messagebox.showinfo("Map generated", f"Your map was saved to:\n\n{result}", parent=self.root)
        elif event == "size_limit":
            self.status.set("The map was not generated because it exceeds the maximum image size.")
            messagebox.showerror(
                "Image is too large",
                f"The image would be {result.width} x {result.height} px, exceeding the configured "
                f"maximum of {result.max_size} px at zoom {result.zoom}.\n\n"
                f"Try setting Map zoom to {result.best_zoom}.",
                parent=self.root,
            )
        else:
            self.status.set("Map generation failed.")
            messagebox.showerror(
                "Generation failed",
                f"The map could not be generated.\n\n{result}",
                parent=self.root,
            )

    def _on_close(self) -> None:
        if self.is_generating and not messagebox.askyesno(
            "Generation in progress",
            "A map is still being generated. Close the application anyway?",
            parent=self.root,
        ):
            return
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    MapGeneratorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
