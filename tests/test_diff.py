"""Tests for src/diff.py — tree_hash, diff_trees, group_by_skill."""

from pathlib import Path
import pytest
from src.diff import tree_hash, diff_trees, group_by_skill


FIXTURES = Path(__file__).parent / "fixtures" / "source"


class TestTreeHash:
    """T3.1: tree_hash 正确计算文件哈希。"""

    def test_empty_dir(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        assert tree_hash(empty) == {}

    def test_single_file(self, tmp_path):
        d = tmp_path / "d"
        d.mkdir()
        (d / "a.txt").write_text("hello")
        result = tree_hash(d)
        assert len(result) == 1
        assert "a.txt" in result
        assert len(result["a.txt"]) == 64  # SHA256 hex

    def test_skips_dot_git(self, tmp_path):
        d = tmp_path / "d"
        d.mkdir()
        (d / ".git").mkdir()
        (d / ".git" / "config").write_text("fake")
        (d / "real.txt").write_text("real")
        result = tree_hash(d)
        assert len(result) == 1
        assert "real.txt" in result
        assert ".git/config" not in result

    def test_same_content_same_hash(self, tmp_path):
        d1 = tmp_path / "d1"
        d1.mkdir()
        (d1 / "x.txt").write_text("same")
        d2 = tmp_path / "d2"
        d2.mkdir()
        (d2 / "x.txt").write_text("same")
        assert tree_hash(d1) == tree_hash(d2)

    def test_different_content_different_hash(self, tmp_path):
        d1 = tmp_path / "d1"
        d1.mkdir()
        (d1 / "x.txt").write_text("hello")
        d2 = tmp_path / "d2"
        d2.mkdir()
        (d2 / "x.txt").write_text("world")
        assert tree_hash(d1) != tree_hash(d2)

    def test_multiple_files(self, tmp_path):
        d = tmp_path / "d"
        d.mkdir()
        (d / "a.txt").write_text("a")
        (d / "b.txt").write_text("b")
        sub = d / "sub"
        sub.mkdir()
        (sub / "c.txt").write_text("c")
        result = tree_hash(d)
        assert len(result) == 3
        assert "sub/c.txt" in result


class TestDiffTrees:
    """T3.1: diff_trees 正确分类文件变更。"""

    def test_no_diff(self):
        h = {"a": "111", "b": "222"}
        a, m, d = diff_trees(h, h.copy())
        assert a == set()
        assert m == set()
        assert d == set()

    def test_added(self):
        src = {"a": "111", "b": "222"}
        base = {"a": "111"}
        a, m, d = diff_trees(src, base)
        assert a == {"b"}
        assert m == set()
        assert d == set()

    def test_modified(self):
        src = {"a": "111", "b": "NEW"}
        base = {"a": "111", "b": "222"}
        a, m, d = diff_trees(src, base)
        assert a == set()
        assert m == {"b"}
        assert d == set()

    def test_deleted(self):
        src = {"a": "111"}
        base = {"a": "111", "b": "222"}
        a, m, d = diff_trees(src, base)
        assert a == set()
        assert m == set()
        assert d == {"b"}

    def test_mixed(self):
        src = {"a": "111", "b": "NEW", "c": "333"}
        base = {"a": "111", "b": "OLD", "d": "444"}
        a, m, d = diff_trees(src, base)
        assert a == {"c"}
        assert m == {"b"}
        assert d == {"d"}


class TestGroupBySkill:
    """T3.1: group_by_skill 正确聚合文件变更。"""

    def test_create_skill(self, tmp_path):
        src = tmp_path / "skills"
        (src / "creative" / "my-skill").mkdir(parents=True)
        (src / "creative" / "my-skill" / "SKILL.md").write_text("# My Skill")
        (src / "creative" / "my-skill" / "ref.md").write_text("ref")

        added = {"creative/my-skill/SKILL.md", "creative/my-skill/ref.md"}
        result = group_by_skill(added, set(), set(), src)
        assert "my-skill" in result
        assert result["my-skill"]["action"] == "create"
        assert result["my-skill"]["category"] == "creative"

    def test_update_skill(self, tmp_path):
        src = tmp_path / "skills"
        (src / "creative" / "my-skill").mkdir(parents=True)
        (src / "creative" / "my-skill" / "SKILL.md").write_text("# My Skill")

        modified = {"creative/my-skill/SKILL.md"}
        result = group_by_skill(set(), modified, set(), src)
        assert "my-skill" in result
        assert result["my-skill"]["action"] == "update"

    def test_delete_skill(self):
        deleted = {"creative/old-skill/SKILL.md"}
        result = group_by_skill(set(), set(), deleted, Path("/nonexistent"))
        assert "old-skill" in result
        assert result["old-skill"]["action"] == "delete"

    def test_multiple_skills(self, tmp_path):
        src = tmp_path / "skills"
        (src / "creative" / "a").mkdir(parents=True)
        (src / "creative" / "a" / "SKILL.md").write_text("a")
        (src / "productivity" / "b").mkdir(parents=True)
        (src / "productivity" / "b" / "SKILL.md").write_text("b")

        added = {"creative/a/SKILL.md", "productivity/b/SKILL.md"}
        result = group_by_skill(added, set(), set(), src)
        assert len(result) == 2
        assert result["a"]["category"] == "creative"
        assert result["b"]["category"] == "productivity"
