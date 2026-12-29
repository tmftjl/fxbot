"""Epic 周免自动领取：纯接口领取免费游戏并推送结果。"""

from . import commands as commands
from .claimer import claim_and_push
from ...utils.tz import SHANGHAI_TZ
from ...core.plugin import PluginMetadata, scheduled
from ...core.scheduler import Daily

__plugin_meta__ = PluginMetadata(
    name="Epic 周免领取",
    description="每个用户可绑定自己的 Epic 账号，通过启动器原生接口自动领取每周免费游戏并私聊推送结果。",
    usage=(
        "#epic授权：绑定你自己的 Epic 账号（生成登录授权链接）\n"
        "#epic授权 <回调链接>：粘贴回调链接完成授权\n"
        "#epic状态：查看授权、推送订阅与上次领取结果\n"
        "#epic赠送：查看当前与即将开始的免费游戏\n"
        "#epic领取：立即检查并领取一次\n"
        "#epic订阅 / #epic取消订阅：开关领取结果的私聊推送\n"
        "#epic解绑：清除本地保存的 Epic 凭据"
    ),
)

def claim_plan(context) -> Daily:
    """每天北京时间 08:05 检查并领取一次（Epic 周免通常周四 08:00 换）。"""
    return Daily((8,), 5, SHANGHAI_TZ)


@scheduled(plan=claim_plan, name="claim")
async def claim_freebies(context) -> None:
    await claim_and_push(context.notifications)
