import { Switch } from '@/components/ui/switch'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'
import type {
  PermissionAccountList,
  PermissionLayer,
  PermissionLevel,
  PermissionScene,
} from '@/lib/api/ops'
import { TagsInput } from '@/components/config/TagsInput'

export const LEVEL_OPTIONS: Array<{ value: PermissionLevel; label: string }> = [
  { value: 'all', label: '所有人' },
  { value: 'member', label: '群成员' },
  { value: 'admin', label: '管理员' },
  { value: 'owner', label: '群主' },
  { value: 'bot_admin', label: 'Bot 管理' },
  { value: 'superuser', label: '超级用户' },
]

export const SCENE_OPTIONS: Array<{ value: PermissionScene; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'group', label: '仅群聊' },
  { value: 'private', label: '仅私聊' },
]

export function levelLabel(value: string): string {
  return LEVEL_OPTIONS.find((option) => option.value === value)?.label ?? value
}

export function sceneLabel(value: string): string {
  return SCENE_OPTIONS.find((option) => option.value === value)?.label ?? value
}

function ListField({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string
  value: string[] | undefined
  onChange: (value: string[]) => void
  disabled?: boolean
}) {
  return (
    <div className="space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <TagsInput value={value ?? []} onChange={onChange} disabled={disabled} />
    </div>
  )
}

interface PermissionLayerEditorProps {
  layer: PermissionLayer
  onChange: (layer: PermissionLayer) => void
  showEnabled?: boolean
  compact?: boolean
  disabled?: boolean
}

/** 权限条目编辑器：开关、场景、等级、白名单与黑名单。 */
export function PermissionLayerEditor({
  layer,
  onChange,
  showEnabled = true,
  compact,
  disabled,
}: PermissionLayerEditorProps) {
  const update = (patch: Partial<PermissionLayer>) => onChange({ ...layer, ...patch })
  const updateList = (
    section: 'whitelist' | 'blacklist',
    type: keyof PermissionAccountList,
    value: string[],
  ) => {
    const current = layer[section] ?? { users: [], groups: [] }
    onChange({ ...layer, [section]: { ...current, [type]: value } })
  }

  return (
    <div className="space-y-3">
      <div
        className={cn(
          'flex items-center gap-y-2',
          compact ? 'flex-nowrap gap-x-3' : 'flex-wrap gap-x-5',
        )}
      >
        {showEnabled && (
          <label className="flex shrink-0 items-center gap-2 text-sm">
            <Switch
              checked={layer.enabled !== false}
              disabled={disabled}
              onCheckedChange={(checked) => update({ enabled: checked })}
            />
            <span className="text-muted-foreground">启用</span>
          </label>
        )}
        <div className={cn('flex items-center gap-2', compact && 'min-w-0 flex-1')}>
          <span className="shrink-0 text-sm text-muted-foreground">场景</span>
          <Select
            value={layer.scene}
            disabled={disabled}
            onValueChange={(value) => update({ scene: value as PermissionScene })}
          >
            <SelectTrigger className={cn('h-9', compact ? 'min-w-0 flex-1' : 'w-[7.5rem]')} aria-label="场景">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {SCENE_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className={cn('flex items-center gap-2', compact && 'min-w-0 flex-1')}>
          <span className="shrink-0 text-sm text-muted-foreground">等级</span>
          <Select
            value={layer.level}
            disabled={disabled}
            onValueChange={(value) => update({ level: value as PermissionLevel })}
          >
            <SelectTrigger className={cn('h-9', compact ? 'min-w-0 flex-1' : 'w-[8.5rem]')} aria-label="权限等级">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {LEVEL_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div
        className={cn(
          'grid gap-3',
          compact ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1 sm:grid-cols-2 xl:grid-cols-4',
        )}
      >
        <ListField
          label="用户白名单"
          value={layer.whitelist?.users}
          disabled={disabled}
          onChange={(value) => updateList('whitelist', 'users', value)}
        />
        <ListField
          label="群白名单"
          value={layer.whitelist?.groups}
          disabled={disabled}
          onChange={(value) => updateList('whitelist', 'groups', value)}
        />
        <ListField
          label="用户黑名单"
          value={layer.blacklist?.users}
          disabled={disabled}
          onChange={(value) => updateList('blacklist', 'users', value)}
        />
        <ListField
          label="群黑名单"
          value={layer.blacklist?.groups}
          disabled={disabled}
          onChange={(value) => updateList('blacklist', 'groups', value)}
        />
      </div>
    </div>
  )
}
