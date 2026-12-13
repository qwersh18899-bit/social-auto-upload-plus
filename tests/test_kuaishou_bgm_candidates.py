"""parse_bgm_candidates 纯逻辑测试（不触网、不开浏览器）。"""
import sys
import types
from pathlib import Path

# uploader.ks_uploader.main 在导入时读 conf；测试环境无 conf.py，先 stub。
_conf = types.ModuleType("conf")
_conf.BASE_DIR = Path(__file__).resolve().parent.parent
_conf.DEBUG_MODE = False
_conf.LOCAL_CHROME_HEADLESS = True
_conf.LOCAL_CHROME_PATH = ""
sys.modules.setdefault("conf", _conf)

from uploader.ks_uploader.main import KS_NOTE_BGM_CANDIDATES, parse_bgm_candidates


def test_default_when_not_provided():
    assert parse_bgm_candidates(None) == KS_NOTE_BGM_CANDIDATES
    assert parse_bgm_candidates([]) == KS_NOTE_BGM_CANDIDATES


def test_none_disables_bgm():
    assert parse_bgm_candidates(["none"]) == []
    assert parse_bgm_candidates(["NONE"]) == []


def test_term_only():
    assert parse_bgm_candidates(["某首歌"]) == [("某首歌", "某首歌", "")]


def test_full_triplet_and_order():
    values = ["搜索词|完整曲名|歌手", "备选曲"]
    assert parse_bgm_candidates(values) == [
        ("搜索词", "完整曲名", "歌手"),
        ("备选曲", "备选曲", ""),
    ]


def test_blank_entries_ignored():
    assert parse_bgm_candidates(["", "  ", "曲名"]) == [("曲名", "曲名", "")]
