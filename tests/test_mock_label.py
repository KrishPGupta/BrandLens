import copy
import shutil

import pytest

from src.data import yelp_adapter as ya
from tests.yelp_mock import make_yelp_files


def test_data_built_from_the_generator_is_labelled_mock(tmp_path, monkeypatch):
    import api.main as m
    mock = make_yelp_files(tmp_path / "mock", weeks=6, per_week=10)
    out = tmp_path / "built" / "yelp_posts.csv"
    ya.main(["--yelp-dir", str(mock), "--brands", "Starbucks", "--out", str(out)])
    assert (out.parent / ".mock").exists()

    cfg = copy.deepcopy(m.CFG)
    cfg["data"]["csv_path"] = str(out)
    cfg["data"]["label"] = "Real reviews from the Yelp Open Dataset"
    monkeypatch.setattr(m, "CFG", cfg)
    assert "MOCK" in m.config()["data_label"]


def test_real_looking_files_without_the_stamp_clear_the_label(tmp_path, monkeypatch):
    import api.main as m
    mock = make_yelp_files(tmp_path / "mock", weeks=6, per_week=10)
    out = tmp_path / "built" / "yelp_posts.csv"
    ya.main(["--yelp-dir", str(mock), "--brands", "Starbucks", "--out", str(out)])
    assert (out.parent / ".mock").exists()

    real = tmp_path / "real"
    shutil.copytree(mock, real)
    (real / "MOCK_YELP_DATA.txt").unlink()                      # stands in for the genuine download
    ya.main(["--yelp-dir", str(real), "--brands", "Starbucks", "--out", str(out)])
    assert not (out.parent / ".mock").exists()

    cfg = copy.deepcopy(m.CFG)
    cfg["data"]["csv_path"] = str(out)
    cfg["data"]["label"] = "Real reviews from the Yelp Open Dataset"
    monkeypatch.setattr(m, "CFG", cfg)
    assert m.config()["data_label"] == "Real reviews from the Yelp Open Dataset"
