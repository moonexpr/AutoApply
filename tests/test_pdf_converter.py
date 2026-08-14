"""Tests for the DOCX to PDF converter's platform guard.

On macOS docx2pdf drives Word over AppleScript. With Word absent that
failure is not reliably catchable, so ``convert_to_pdf`` must not reach
docx2pdf at all -- it goes straight to the LibreOffice CLI. The platform
is monkeypatched rather than skipped, so these run everywhere.
"""

from __future__ import annotations

import sys
from pathlib import Path
from subprocess import CompletedProcess
from types import ModuleType

import pytest

from src.documents import pdf_converter
from src.documents.pdf_converter import convert_to_pdf


@pytest.fixture
def docx(tmp_path: Path) -> Path:
    source = tmp_path / "resume.docx"
    source.write_bytes(b"PK\x03\x04 not really a docx")
    return source


@pytest.fixture
def docx2pdf_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Install a fake docx2pdf and record what it was asked to convert."""
    calls: list[tuple[str, str]] = []

    def convert(source: str, target: str) -> None:
        calls.append((source, target))
        Path(target).write_bytes(b"%PDF-docx2pdf")

    module = ModuleType("docx2pdf")
    module.convert = convert  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "docx2pdf", module)
    return calls


@pytest.fixture
def libreoffice(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Make LibreOffice discoverable and record the commands it is given."""
    commands: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        return "soffice" if name in {"libreoffice", "soffice"} else None

    def fake_run(cmd, **kwargs):
        commands.append(cmd)
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        Path(outdir, Path(cmd[-1]).with_suffix(".pdf").name).write_bytes(b"%PDF-soffice")
        return CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(pdf_converter.shutil, "which", fake_which)
    monkeypatch.setattr(pdf_converter.subprocess, "run", fake_run)
    return commands


def _word_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(pdf_converter, "_MACOS_WORD_PATHS", (str(tmp_path / "absent.app"),))


def _word_present(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    installed = tmp_path / "Microsoft Word.app"
    installed.mkdir()
    monkeypatch.setattr(pdf_converter, "_MACOS_WORD_PATHS", (str(installed),))


class TestWordAvailability:
    def test_non_darwin_always_available(self, monkeypatch, tmp_path):
        monkeypatch.setattr(pdf_converter.sys, "platform", "linux")
        _word_missing(monkeypatch, tmp_path)
        assert pdf_converter._word_available() is True

    def test_darwin_without_word(self, monkeypatch, tmp_path):
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_missing(monkeypatch, tmp_path)
        assert pdf_converter._word_available() is False

    def test_darwin_with_word(self, monkeypatch, tmp_path):
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_present(monkeypatch, tmp_path)
        assert pdf_converter._word_available() is True


class TestConvertToPdf:
    def test_skips_docx2pdf_when_word_absent_on_macos(
        self, monkeypatch, tmp_path, docx, docx2pdf_calls, libreoffice
    ):
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_missing(monkeypatch, tmp_path)

        result = convert_to_pdf(docx)

        assert docx2pdf_calls == []
        assert len(libreoffice) == 1
        assert result.read_bytes() == b"%PDF-soffice"

    def test_uses_docx2pdf_when_word_present_on_macos(
        self, monkeypatch, tmp_path, docx, docx2pdf_calls, libreoffice
    ):
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_present(monkeypatch, tmp_path)

        result = convert_to_pdf(docx)

        assert len(docx2pdf_calls) == 1
        assert libreoffice == []
        assert result.read_bytes() == b"%PDF-docx2pdf"

    def test_uses_docx2pdf_off_darwin_regardless_of_word_paths(
        self, monkeypatch, tmp_path, docx, docx2pdf_calls, libreoffice
    ):
        monkeypatch.setattr(pdf_converter.sys, "platform", "linux")
        _word_missing(monkeypatch, tmp_path)

        result = convert_to_pdf(docx)

        assert len(docx2pdf_calls) == 1
        assert result.read_bytes() == b"%PDF-docx2pdf"

    def test_falls_back_when_docx2pdf_raises(self, monkeypatch, tmp_path, docx, libreoffice):
        module = ModuleType("docx2pdf")

        def convert(source: str, target: str) -> None:
            raise RuntimeError("Word refused the AppleEvent")

        module.convert = convert  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "docx2pdf", module)
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_present(monkeypatch, tmp_path)

        result = convert_to_pdf(docx)

        assert len(libreoffice) == 1
        assert result.read_bytes() == b"%PDF-soffice"

    def test_raises_when_no_converter_available(self, monkeypatch, tmp_path, docx):
        monkeypatch.setattr(pdf_converter.sys, "platform", "darwin")
        _word_missing(monkeypatch, tmp_path)
        monkeypatch.setattr(pdf_converter.shutil, "which", lambda name: None)

        with pytest.raises(RuntimeError, match="Could not convert to PDF"):
            convert_to_pdf(docx)

    def test_missing_source_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            convert_to_pdf(tmp_path / "nope.docx")
