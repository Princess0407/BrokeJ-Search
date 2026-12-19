"""Stage 7: the Neovim-style terminal file picker, tested as a standalone
screen (not yet wired into onboarding -- that's stage 8) against a synthetic
temp directory tree. Never touches the owner's real files."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from textual.app import App
from textual.widgets import DataTable, Input

from cairn.tui.file_picker import FilePickerScreen


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "resumes").mkdir()
    (tmp_path / "resumes" / "resume_2026.pdf").write_bytes(b"%PDF-1.4 fake")
    (tmp_path / "resumes" / "old_resume.docx").write_bytes(b"not a real docx")
    (tmp_path / "resumes" / "cover_letter.pdf").write_bytes(b"%PDF-1.4 fake2")
    (tmp_path / "resumes" / "nested").mkdir()
    (tmp_path / "resumes" / "nested" / "deep.pdf").write_bytes(b"%PDF-1.4 deep")
    return tmp_path / "resumes"


class _HarnessApp(App[None]):
    def __init__(self, start_dir: Path) -> None:
        super().__init__()
        self.selected: Path | None = None
        self.cancelled = False
        self._start_dir = start_dir

    def on_mount(self) -> None:
        self.push_screen(
            FilePickerScreen(
                start_dir=self._start_dir,
                extensions={".pdf"},
                on_selected=self._on_selected,
                on_cancel=self._on_cancel,
            )
        )

    def _on_selected(self, path: Path) -> None:
        self.selected = path

    def _on_cancel(self) -> None:
        self.cancelled = True


def test_lists_only_allowed_extensions_and_hides_dotfiles(tree: Path) -> None:
    (tree / ".hidden.pdf").write_bytes(b"%PDF-1.4")
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, FilePickerScreen)
            names = {e.name for e in screen._entries}
            assert names == {"cover_letter.pdf", "resume_2026.pdf", "nested"}

    asyncio.run(scenario())


def test_enter_opens_directory_then_selects_file(tree: Path) -> None:
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            screen = app.screen
            table = screen.query_one("#picker-table", DataTable)
            # "nested" sorts first (directories before files).
            table.cursor_coordinate = (0, 0)
            await pilot.press("enter")
            await pilot.pause()
            assert screen._dir == (app._start_dir / "nested").resolve()
            table.cursor_coordinate = (0, 0)
            await pilot.press("enter")
            await pilot.pause()
            assert app.selected == (app._start_dir / "nested" / "deep.pdf").resolve()

    asyncio.run(scenario())


def test_h_goes_to_parent_directory(tree: Path) -> None:
    app = _HarnessApp(tree / "nested")

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            screen = app.screen
            await pilot.press("h")
            await pilot.pause()
            assert screen._dir == tree.resolve()

    asyncio.run(scenario())


def test_search_filters_by_filename(tree: Path) -> None:
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            screen = app.screen
            await pilot.press("/")
            await pilot.pause()
            search = screen.query_one("#picker-search", Input)
            search.value = "cover"
            await pilot.press("enter")
            await pilot.pause()
            names = {e.name for e in screen._entries}
            assert names == {"cover_letter.pdf"}

    asyncio.run(scenario())


def test_q_cancels(tree: Path) -> None:
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            assert app.cancelled is True
            assert app.selected is None

    asyncio.run(scenario())


def test_typing_a_full_path_selects_directly(tree: Path) -> None:
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            screen = app.screen
            await pilot.press("/")
            await pilot.pause()
            search = screen.query_one("#picker-search", Input)
            search.value = str(tree / "cover_letter.pdf")
            await pilot.press("enter")
            await pilot.pause()
            assert app.selected == (tree / "cover_letter.pdf").resolve()

    asyncio.run(scenario())


def test_original_file_is_never_moved_or_modified(tree: Path) -> None:
    target = tree / "cover_letter.pdf"
    original_bytes = target.read_bytes()
    app = _HarnessApp(tree)

    async def scenario() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("/")
            await pilot.pause()
            search = app.screen.query_one("#picker-search", Input)
            search.value = str(target)
            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(scenario())
    assert target.exists()
    assert target.read_bytes() == original_bytes
