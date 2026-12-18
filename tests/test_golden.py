"""End to end: run the CLI on data/ offline and compare with the committed output/."""

import shutil
import urllib.request
from pathlib import Path

import pytest

from ledger.__main__ import main

ROOT = Path(__file__).resolve().parent.parent
FX_FIXTURE = Path(__file__).parent / "fixtures" / "fx_frankfurter.json"


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the golden test must not call the network")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.mark.parametrize("name", ["ledger.csv", "pnl.csv", "anomalies.csv"])
def test_cli_output_matches_committed_files(tmp_path, no_network, name):
    cache = tmp_path / "fx.json"
    shutil.copy(FX_FIXTURE, cache)  # saved Frankfurter response, so this runs offline
    out = tmp_path / "output"

    assert main(["--input", str(ROOT / "data"), "--out", str(out), "--fx-cache", str(cache)]) == 0

    assert (out / name).read_text() == (ROOT / "output" / name).read_text()


def test_missing_input_fails_cleanly(tmp_path, capsys):
    assert main(["--input", str(tmp_path / "nope"), "--out", str(tmp_path / "out")]) == 2
    assert "missing input file" in capsys.readouterr().err
