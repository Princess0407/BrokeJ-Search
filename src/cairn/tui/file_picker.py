"""A Neovim-style terminal file picker: `j`/`k` or arrows navigate, `Enter`
opens a directory or selects a file, `/` searches by filename, `h` goes to
the parent directory, `q`/`Esc` cancels. Generic — callers supply the
allowed extensions and start directory; this never writes to or moves
anything, it only reports back the path the candidate picked.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Input, Static


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}TB"


class FilePickerScreen(Screen[None]):
    """Picks one file under `start_dir` whose suffix is in `extensions`
    (case-insensitive, e.g. `{".pdf"}`). Calls `on_selected(path)` with the
    fully resolved path once confirmed, or `on_cancel()` if the candidate
    backs out."""

    DEFAULT_CSS = """
    FilePickerScreen { align: center middle; }
    #picker-panel {
        width: 90%; height: 80%; border: round $border; padding: 1 2; background: $surface;
    }
    #picker-path { color: $text-muted; margin-bottom: 1; }
    #picker-table { height: 1fr; }
    #picker-help { color: $text-muted; margin-top: 1; }
    #picker-search { display: none; }
    """

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("h", "parent_dir", "Parent dir"),
        Binding("l", "open_selected", "Open/select", show=False),
        Binding("/", "focus_search", "Search"),
        Binding("escape", "cancel", "Cancel"),
        Binding("q", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        start_dir: Path,
        extensions: set[str],
        on_selected: Callable[[Path], None],
        on_cancel: Callable[[], None],
        title: str = "Select a file",
    ) -> None:
        super().__init__()
        self._dir = start_dir.resolve()
        self._extensions = {e.lower() for e in extensions}
        self._on_selected = on_selected
        self._on_cancel = on_cancel
        self._title = title
        self._entries: list[Path] = []
        self._search = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="picker-panel"):
            yield Static(self._title, classes="section-title")
            yield Static(str(self._dir), id="picker-path")
            yield Input(
                placeholder="Search filenames, or type a full path and press enter",
                id="picker-search",
            )
            table: DataTable[str] = DataTable(id="picker-table", cursor_type="row")
            table.add_columns("Name", "Size")
            yield table
            yield Static(
                "j/k ↑/↓ navigate  •  enter open/select  •  h parent  •  / search  •  q/esc cancel",
                id="picker-help",
            )

    def on_mount(self) -> None:
        self.query_one("#picker-table", DataTable).focus()
        self._refresh()

    def _refresh(self) -> None:
        table = self.query_one("#picker-table", DataTable)
        table.clear()
        self.query_one("#picker-path", Static).update(str(self._dir))
        try:
            children = sorted(
                self._dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold())
            )
        except OSError:
            children = []
        self._entries = []
        search = self._search.casefold()
        for child in children:
            if child.name.startswith("."):
                continue
            is_dir = child.is_dir()
            if not is_dir and child.suffix.lower() not in self._extensions:
                continue
            if search and search not in child.name.casefold():
                continue
            self._entries.append(child)
            size = "" if is_dir else _human_size(child.stat().st_size)
            name = f"{child.name}/" if is_dir else child.name
            table.add_row(name, size, key=str(child))
        if self._entries:
            table.move_cursor(row=0)

    def _selected_path(self) -> Path | None:
        table = self.query_one("#picker-table", DataTable)
        if table.row_count == 0 or table.cursor_row < 0:
            return None
        row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
        return Path(str(row_key.value))

    def action_cursor_down(self) -> None:
        self.query_one("#picker-table", DataTable).action_cursor_down()

    def action_cursor_up(self) -> None:
        self.query_one("#picker-table", DataTable).action_cursor_up()

    def action_parent_dir(self) -> None:
        if self._dir.parent != self._dir:
            self._dir = self._dir.parent
            self._search = ""
            self._refresh()

    def action_open_selected(self) -> None:
        self._open_or_select(self._selected_path())

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._open_or_select(Path(str(event.row_key.value)))

    def _open_or_select(self, path: Path | None) -> None:
        if path is None:
            return
        if path.is_dir():
            self._dir = path.resolve()
            self._search = ""
            self._refresh()
            return
        self._confirm_selection(path)

    def _confirm_selection(self, path: Path) -> None:
        self._on_selected(path.resolve())

    def action_focus_search(self) -> None:
        search_input = self.query_one("#picker-search", Input)
        search_input.display = True
        search_input.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "picker-search":
            return
        value = event.value.strip()
        event.input.value = ""
        event.input.display = False
        self.query_one("#picker-table", DataTable).focus()
        if not value:
            return
        candidate = Path(value).expanduser()
        if candidate.is_dir():
            self._dir = candidate.resolve()
            self._search = ""
            self._refresh()
            return
        if candidate.is_file():
            self._confirm_selection(candidate.resolve())
            return
        # Not a path on disk -- treat it as a filename filter instead.
        self._search = value
        self._refresh()

    def action_cancel(self) -> None:
        search_input = self.query_one("#picker-search", Input)
        if search_input.has_focus:
            search_input.display = False
            self._search = ""
            self.query_one("#picker-table", DataTable).focus()
            self._refresh()
            return
        self._on_cancel()
