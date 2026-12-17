import tarfile

import pandas as pd
import pytest

from src.data import yelp_adapter as ya
from tests.yelp_mock import make_yelp_files

BRANDS = ["Chipotle Mexican Grill:Chipotle", "Starbucks", "McDonald's"]


@pytest.fixture(scope="module")
def folder_and_tar(tmp_path_factory):
    folder = make_yelp_files(tmp_path_factory.mktemp("yelp"), weeks=12, per_week=40)
    tar_path = tmp_path_factory.mktemp("tar") / "yelp_dataset.tar"
    with tarfile.open(tar_path, "w") as tar:                      # the real download is a plain tar of the json files
        for f in sorted(folder.glob("*.json")):
            tar.add(f, arcname=f.name)
    return folder, tar_path


def test_reading_from_the_tar_gives_exactly_the_same_data(folder_and_tar):
    folder, tar_path = folder_and_tar
    from_folder = ya.build(folder, BRANDS, salt=b"k" * 16)
    from_tar = ya.build(tar_path, BRANDS, salt=b"k" * 16)
    pd.testing.assert_frame_equal(from_folder, from_tar)


def test_the_brand_list_works_from_the_tar(folder_and_tar, capsys):
    _, tar_path = folder_and_tar
    ya.list_brands(ya._find(tar_path, "business"), top=3)
    out = capsys.readouterr().out
    assert "Starbucks" in out and "Chipotle" in out


def test_a_file_that_is_not_a_tar_is_refused_helpfully(tmp_path):
    bad = tmp_path / "notes.txt"
    bad.write_text("hello")
    with pytest.raises(SystemExit) as e:
        ya._find(bad, "business")
    assert "not a .tar archive" in str(e.value)


def test_a_tar_missing_a_file_names_the_problem(tmp_path):
    folder = make_yelp_files(tmp_path / "y", weeks=2, per_week=5)
    tar_path = tmp_path / "partial.tar"
    with tarfile.open(tar_path, "w") as tar:
        tar.add(folder / "yelp_academic_dataset_business.json", arcname="yelp_academic_dataset_business.json")
    with pytest.raises(SystemExit) as e:
        ya._find(tar_path, "review")
    assert "No *review*.json file inside" in str(e.value)
