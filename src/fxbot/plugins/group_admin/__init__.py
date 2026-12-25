"""群管理、违禁词和入群验证。"""

from . import tools as tools, banwords as banwords, commands as commands, join_verify as join_verify, recall as recall
from ...core.plugin import PluginMetadata

__plugin_meta__ = PluginMetadata(
    name="群管理",
    description="群管理、违禁词、入群验证码验证与批量撤回。",
    usage="#禁言 @成员 10分钟；#撤回10；#撤回10m；#开启进群验证",
)
