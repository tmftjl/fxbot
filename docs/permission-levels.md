# 插件权限等级

`PermLevel` 是 `IntEnum`，可以直接使用 `<`、`>=` 等整数比较运算。

| 身份 | 等级 | 数值 |
| --- | --- | --- |
| 低权限 | `LOW` | 0 |
| 普通成员 | `MEMBER` | 1 |
| 群管理员 | `ADMIN` | 2 |
| 群主 | `OWNER` | 3 |
| Bot 管理员 | `BOT_ADMIN` | 4 |
| 超级用户 | `SUPERUSER` | 5 |

通过应用提供的 `authorizer` 查询等级：

```python
from fxbot.permission import PermLevel

operator_level = authorizer.level(event)
target_level = authorizer.member_level(event.target, target_user_id, role=target_role)

if operator_level > target_level:
    ...

if operator_level >= PermLevel.ADMIN:
    ...
```

`level(event)` 使用真实事件中的操作者和群角色。`member_level` 使用指定用户、已知群角色以及当前系统和权限配置中的管理员名单；这两个方法均不调用平台接口。系统身份优先于群身份。群事件缺失角色时按普通成员处理，不推断管理权限。

`PermLevel.from_role(role)` 只转换平台角色，不合并系统身份；未知角色返回 `LOW`。Bot 执行群操作时应按平台角色检查能力，不能因为 Bot 账号在系统管理员名单中就提升平台权限。需要确认目标群角色的操作，应先通过平台接口查询；查询失败或角色未知时拒绝执行。

等级表示身份高低。功能开关、场景限制和黑白名单仍由路由、工具入口的 `authorizer.check(feature, event)` 检查。
