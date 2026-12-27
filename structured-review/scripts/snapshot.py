"""只读项目内真实路径。"""
import hashlib
import json
import os
from pathlib import Path


def require(ok, message):
	if not ok:
		raise ValueError(message)


def unique(pairs):
	result = {}
	for key, value in pairs:
		require(key not in result, f"重复字段 {key!r}")
		result[key] = value
	return result


def parse_input(text):
	"""新输入严检，历史快照仍按原规则验链。"""
	def invalid(value):
		raise ValueError(f"非法 JSON 数值 {value}")

	return json.loads(text.lstrip("\ufeff"), object_pairs_hook=unique, parse_constant=invalid)


def digest(data):
	text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
	return hashlib.sha256(text.encode()).hexdigest()


def local(root, path):
	p = Path(path)
	require(not p.anchor and ".." not in p.parts and ":" not in str(p), "仅接受项目相对路径")
	here = root
	for part in p.parts:
		here = here / part
		require(not here.is_symlink() and not getattr(here, "is_junction", lambda: False)(),
				f"跳过会导致证据不完整，请改用真实路径 {here}")
	require(here.resolve().is_relative_to(root), "路径超出项目")
	return here


SKIP = {".git", "reviews"}


def snapshot(root, paths):
	require(isinstance(paths, list) and paths and all(isinstance(p, str) and p.strip() for p in paths),
			"缺少审查范围")
	result = {}

	def visit(path):
		name = path.relative_to(root).as_posix()
		require(not any(p.lower() in SKIP for p in Path(name).parts),
				"不能将台账或 Git 元数据作为输入")
		local(root, name)
		if path.is_dir():
			result[name + "/"] = "dir"
			for child in sorted(path.iterdir()):
				if child.name.lower() not in SKIP:
					visit(child)
		elif path.is_file():
			with path.open("rb") as stream:
				result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
		elif not os.path.lexists(path):
			result[name] = "missing"
		else:
			raise ValueError(f"不是普通文件 {name}")

	for path in paths:
		visit(local(root, path))
	return dict(paths=paths, files=result, token=digest([paths, result]))


def diff(previous, current):
	before, after = previous.get("files", {}), current["files"]
	return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
