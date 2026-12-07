"""把视频解析群开关迁移为按群记录结构；默认处理 data/video_parser/groups.json。"""

from __future__ import annotations

import sys
import json
import shutil
import argparse
from pathlib import Path
from datetime import datetime, timezone

from fxbot.utils.json_file import read_json, write_json


def migrate(path: Path, *, backup: bool = True) -> dict[str, object]:
    """disabled_groups 转为 groups；已是新结构时只报告，不重复写。"""
    data = read_json(path, lambda: None)
    if data is None:
        return {"status": "missing", "path": str(path), "groups": 0}
    if not isinstance(data, dict):
        raise ValueError("群开关文件必须是 JSON 对象")
    if "groups" in data:
        if not isinstance(data["groups"], dict):
            raise ValueError("groups 必须是对象")
        return {"status": "already_migrated", "path": str(path), "groups": len(data["groups"])}
    disabled = data.get("disabled_groups")
    if not isinstance(disabled, list):
        raise ValueError("旧文件缺少 disabled_groups 列表")
    groups = {str(group_id): {"parse_enabled": False, "upload_enabled": True} for group_id in disabled}
    result: dict[str, object] = {"status": "migrated", "path": str(path), "groups": len(groups)}
    if backup:
        target = path.with_name(f"{path.name}.bak-{datetime.now(timezone.utc):%Y%m%d%H%M%S}")
        shutil.copy2(path, target)
        result["backup"] = str(target)
    write_json(path, {"groups": groups})
    return result


def main() -> None:
    """运行迁移并输出 JSON 结果。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        type=Path,
        default=Path("data/video_parser/groups.json"),
        help="视频解析群开关文件路径",
    )
    parser.add_argument("--no-backup", action="store_true", help="不生成备份文件")
    args = parser.parse_args()
    result = migrate(args.path, backup=not args.no_backup)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
