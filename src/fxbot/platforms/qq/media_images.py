"""QQ 官方 Markdown 素材图上传与清理。"""

from __future__ import annotations

import hashlib

from .codec import api_path
from .models import MediaImageReturn, MediaImagePrepareReturn
from ...core.errors import ActionFailed

MAX_MEDIA_IMAGE_BYTES = 10 * 1024 * 1024


def _detect_image(data: bytes) -> tuple[str, str] | None:
    """按文件头识别素材图格式，返回 (Content-Type, 扩展名)。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


async def upload_media_image(actions, data: bytes) -> tuple[str, str]:
    """上传 Markdown 素材图，返回 (image_id, qqbot-media 引用地址)。"""
    if not data or len(data) > MAX_MEDIA_IMAGE_BYTES:
        raise ActionFailed("QQ 素材图大小必须在 10MB 以内")
    detected = _detect_image(data)
    if detected is None:
        raise ActionFailed("QQ 素材图仅支持 PNG/JPEG/GIF/WEBP")
    content_type, extension = detected
    prepared = MediaImagePrepareReturn.model_validate(
        await actions._request(
            "POST",
            api_path("v2", "media-images", "prepare"),
            json={
                "file_name": f"image{extension}",
                "file_size": len(data),
                "content_type": content_type,
                "md5": hashlib.md5(data).hexdigest(),
                "sha1": hashlib.sha1(data).hexdigest(),
            },
        )
    )
    etag = await actions.put_upload_part(
        presigned_url=prepared.presigned_url, data=data, content_type=content_type
    )
    digest = etag if isinstance(etag, str) and len(etag) == 32 else hashlib.md5(data).hexdigest()
    completed = MediaImageReturn.model_validate(
        await actions._request(
            "POST",
            api_path("v2", "media-images", "complete"),
            json={"upload_id": prepared.upload_id, "md5": digest},
        )
    )
    if not completed.url.startswith("qqbot-media://"):
        raise ActionFailed("QQ 素材图返回的引用地址无效")
    return completed.image_id, completed.url


async def delete_media_image(actions, image_id: str) -> None:
    """删除素材图释放配额；已发送消息中的图片不受影响。"""
    await actions._request("DELETE", api_path("v2", "media-images", image_id, "delete"))
