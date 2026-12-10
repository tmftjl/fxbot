"""视频解析数据结构。"""

from __future__ import annotations

from pathlib import Path
from datetime import datetime
from dataclasses import field, dataclass


@dataclass(slots=True)
class VideoResult:
    """单条视频解析结果。"""

    platform: str
    title: str
    video_url: str | None = None
    cover_url: str | None = None
    image_urls: list[str] = field(default_factory=list)
    duration: float | None = None
    source_url: str | None = None
    text: str | None = None
    audio_url: str | None = None
    video_backup_urls: list[str] = field(default_factory=list)
    audio_backup_urls: list[str] = field(default_factory=list)
    author_name: str = ""
    author_avatar: str = ""
    published_at: datetime | None = None
    headers: dict[str, str] = field(default_factory=dict)
    # 解析阶段已生成的本地媒体（如直播录制片段），存在时无需再下载。
    local_video_path: Path | None = None
    # 摘要里追加的信息行，用于直播等没有媒体可展示的场景。
    extra_lines: list[str] = field(default_factory=list)

    @property
    def display_title(self) -> str:
        """返回可展示标题。"""
        title = self.title.strip() if self.title else ""
        return title or f"{self.platform}内容"
