"""按成员批量撤回群消息。"""

from . import commands as commands
from ...core.plugin import PluginMetadata

__plugin_meta__ = PluginMetadata(
    name="批量撤回",
    description="按成员批量撤回最近一段时间或最近若干条消息。",
    usage="#撤回10m；#撤回10",
)
