"""The crop check looks at the file itself: a crop that is not there is a finding, and a crop the filesystem
refuses to look at is a fatal error on every Python version."""
import os

import pytest

import gwt_blog as B


def test_a_regular_file_is_a_crop(tmp_path):
    (tmp_path / 'a.png').write_bytes(b'x')
    assert B.regular_file(tmp_path / 'a.png') is True


def test_a_file_that_is_not_there_is_only_missing(tmp_path):
    assert B.regular_file(tmp_path / 'none.png') is False
    (tmp_path / 'a.png').write_bytes(b'x')
    assert B.regular_file(tmp_path / 'a.png' / 'below.png') is False


def test_a_folder_and_a_symlink_are_not_crops(tmp_path):
    (tmp_path / 'a.png').write_bytes(b'x')
    (tmp_path / 'folder.png').mkdir()
    os.symlink(tmp_path / 'a.png', tmp_path / 'link.png')
    assert B.regular_file(tmp_path / 'folder.png') is False
    assert B.regular_file(tmp_path / 'link.png') is False


def test_a_name_the_filesystem_refuses_is_an_error_not_a_missing_file(tmp_path):
    with pytest.raises(OSError):
        B.regular_file(tmp_path / ('x' * 300 + '.png'))


def test_a_missing_crop_is_a_finding_and_a_refused_name_is_fatal(tmp_path):
    assert B.crop_problems('reading 1', {'recorte': 'none.png'}, (), tmp_path) == [
        'reading 1: the crop is not a regular file in the crops directory']
    with pytest.raises(OSError):
        B.crop_problems('reading 1', {'recorte': 'x' * 300 + '.png'}, (), tmp_path)
