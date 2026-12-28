"""核对双入口。备份必须用新目录，切换与回退只在临时副本内执行。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "structured-review"
OWNERS = ("workspace", "cc-switch")
LINKS = {"agents": "workspace", "codex": "cc-switch"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def locations(repo, home):
    return {"workspace": repo / NAME, **{
        key: home / ("." + key) / "skills" / NAME for key in ("agents", "codex", "cc-switch")}}


def linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0)
                                     & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def files(root):
    """按原始字节计入隐藏文件和换行，拒绝包内链接及非常规文件。"""
    hashes = {}

    def walk(path):
        check(not linked(path), f"包中不允许链接或重解析点 {path}")
        if path.is_dir():
            for child in sorted(path.iterdir()):
                walk(child)
        else:
            check(path.is_file(), f"非常规文件 {path}")
            hashes[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()

    walk(root)
    return hashes


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf8")


def package(root):
    hashes = files(root)
    check({"SKILL.md", "scripts/review.py"} <= hashes.keys(), f"包不完整 {root}")
    head = (root / "SKILL.md").read_text("utf-8-sig").split("---\n", 2)
    check(len(head) == 3 and not head[0] and "name: " + NAME in head[1].splitlines(),
          f"技能标识不符 {root}")
    version_pattern = r'[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?'
    versions = re.findall(rf'^ +version: "({version_pattern})" *$', head[1], re.M)
    check(len(versions) == 1, f"版本号无效 {root}")
    return dict(version=versions[0], count=len(hashes), sha256=sha256(encoded(hashes)).hexdigest()), hashes


def inventory(repo=ROOT, home=Path.home()):
    paths = locations(repo, home)
    sources, trees = {}, {}
    for owner in OWNERS:
        path = paths[owner]
        check(path.resolve(strict=True) == path, f"来源目录不能重定向 {path}")
        meta, trees[owner] = package(path)
        sources[owner] = dict(meta, path=str(path), kind="directory")
    for name, owner in LINKS.items():
        path, target = paths[name], paths[owner]
        check(path.parent.resolve(strict=True) == path.parent and linked(path), f"入口不是独立链接 {path}")
        raw = os.readlink(path)
        direct = path.parent / raw.removeprefix("\\\\?\\")
        check(Path(os.path.normpath(direct)) == target and path.resolve(strict=True) == target,
              f"入口指向异常 {path}")
        kind = "symlink" if path.is_symlink() else "junction"
        sources[name] = dict(sources[owner], path=str(path), kind=kind, target=str(target), link=raw)
    return dict(schema=1, sources=sources, files=trees)


def backup_path(dest, paths):
    check(dest.is_absolute() and ".." not in dest.parts, "请指定绝对备份路径，禁用上级跳转")
    check(dest.parent.resolve(strict=True) == dest.parent, "备份父目录不能重定向")
    for path in paths.values():
        check(not dest.is_relative_to(path.parent), "备份必须独立于仓库和技能目录")
    if os.path.lexists(dest):
        check(not linked(dest) and dest.is_dir(), "备份入口不是普通目录")


def verify_copies(dest, manifest):
    for key in OWNERS:
        check(files(dest / key) == manifest["files"][key], f"{key} 备份内容不一致")


def make_link(path, target, kind):
    """无创建符号链接权限的 Windows 主机改在副本用目录联接，实际类型由清单报告。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "symlink" or os.name != "nt":
        try:
            path.symlink_to(target, target_is_directory=True)
            return
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise
    import _winapi
    _winapi.CreateJunction(str(target), str(path))


def move_new(src, dest):
    check(not os.path.lexists(dest), f"目标已存在 {dest}")
    src.rename(dest)


def rehearse(dest, manifest):
    verify_copies(dest, manifest)
    meta = manifest["sources"]
    check(meta["workspace"]["version"] != meta["cc-switch"]["version"], "禁止同版本替换")
    with tempfile.TemporaryDirectory(prefix="版本 演练-") as temp:
        base = Path(temp).resolve()
        repo, home = base / "项目", base / "用户"
        paths = locations(repo, home)
        for owner in OWNERS:
            shutil.copytree(dest / owner, paths[owner])
        for key, owner in LINKS.items():
            make_link(paths[key], paths[owner], meta[key]["kind"])
        original = inventory(repo, home)
        check(original["files"] == manifest["files"], "演练副本与备份不一致")
        active, saved, candidate = paths["cc-switch"], base / "旧版", base / "候选"
        shutil.copytree(paths["workspace"], candidate)
        move_new(active, saved)
        moved = False
        try:
            move_new(candidate, active)
            moved = True
            current = inventory(repo, home)
            check(current["files"]["cc-switch"] == manifest["files"]["workspace"], "切换结果不匹配")
            for key in LINKS:
                check(current["sources"][key]["link"] == original["sources"][key]["link"], "入口链接已变化")
        finally:
            if moved:
                move_new(active, candidate)
            move_new(saved, active)
            check(inventory(repo, home) == original, "未恢复演练前的内容或链接")
        return dict(scope="temporary-copy", links={k: original["sources"][k]["kind"] for k in LINKS},
                    codex_sha256=[s["sources"]["codex"]["sha256"] for s in (original, current, original)],
                    restored=True)


def audit(repo=ROOT, home=Path.home(), *, backup=None, verify=None, simulate=False):
    check(backup is None or verify is None, "备份与校验不能同时指定")
    paths = locations(repo, home)
    manifest = inventory(repo, home)
    result = {"sources": manifest["sources"], "manifest_sha256": sha256(encoded(manifest)).hexdigest()}
    dest = backup if backup is not None else verify
    if dest is None:
        check(not simulate, "演练前需要独立备份")
        return result
    backup_path(dest, paths)
    record = dest / "manifest.json"
    if backup is not None:
        dest.mkdir(exist_ok=False)
        for key in OWNERS:
            shutil.copytree(paths[key], dest / key, symlinks=True)
        verify_copies(dest, manifest)
        check(inventory(repo, home) == manifest, "备份期间来源发生变化")
        with record.open("xb") as fp:
            fp.write(encoded(manifest))
    check(not linked(record) and record.is_file() and record.read_bytes() == encoded(manifest),
          "清单或来源发生变化，停止操作")
    verify_copies(dest, manifest)
    result["verified_backup"] = str(dest)
    if simulate:
        result["rehearsal"] = rehearse(dest, manifest)
        verify_copies(dest, manifest)
        check(inventory(repo, home) == manifest, "演练期间真实来源发生变化")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--backup", type=Path, help="新建独立备份，指定不存在的绝对路径")
    mode.add_argument("--verify", type=Path, help="核实已有备份及真实来源未漂移")
    parser.add_argument("--rehearse", action="store_true", help="仅在隔离副本模拟切换及回退")
    args = parser.parse_args()
    try:
        report = audit(backup=args.backup, verify=args.verify, simulate=args.rehearse)
    except (OSError, ValueError, RuntimeError, shutil.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
