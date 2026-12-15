import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown, Pencil, Plus, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'

import { TagsInput } from '@/components/config'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { aiChatApi, type ChatTenant } from '@/lib/api/ai'
import { cn } from '@/lib/utils'

/* ---------------- 会话目录 ---------------- */

let tenantsCache: Promise<ChatTenant[]> | null = null

function fetchTenants(): Promise<ChatTenant[]> {
  if (!tenantsCache) {
    tenantsCache = aiChatApi.tenants().catch((error) => {
      tenantsCache = null
      throw error
    })
  }
  return tenantsCache
}

export function useChatTenants(): { tenants: ChatTenant[]; loading: boolean } {
  const [tenants, setTenants] = useState<ChatTenant[]>([])
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let alive = true
    fetchTenants()
      .then((list) => {
        if (alive) setTenants(list)
      })
      .catch(() => {
        /* 读取会话失败时退回手动输入 */
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])
  return { tenants, loading }
}

function splitTenant(value: string): { platform: string; scene: string; target: string } | null {
  const parts = value.split(':')
  if (parts.length < 4) return null
  return { platform: parts[0], scene: parts[2], target: parts.slice(3).join(':') }
}

/* ---------------- 通用可输入下拉 ---------------- */

interface ComboboxFieldProps {
  value: string
  options: Array<{ value: string; label?: string }>
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

interface DropdownRect {
  left: number
  top: number
  width: number
  maxHeight: number
}

/** 受控下拉：可手输；面板用 fixed 定位挂在 body 上，不依赖 Popover 的关闭逻辑。 */
export function ComboboxField({
  value,
  options,
  onChange,
  placeholder,
  disabled,
}: ComboboxFieldProps) {
  const [open, setOpen] = useState(false)
  const [rect, setRect] = useState<DropdownRect | null>(null)
  const anchorRef = useRef<HTMLDivElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  const exact = options.some((option) => option.value === value)
  const keyword = exact ? '' : value.trim().toLowerCase()
  const filtered = useMemo(() => {
    if (!keyword) return options
    return options.filter((option) =>
      `${option.value} ${option.label ?? ''}`.toLowerCase().includes(keyword),
    )
  }, [options, keyword])

  const measure = () => {
    const anchor = anchorRef.current
    if (!anchor) return
    const box = anchor.getBoundingClientRect()
    const below = window.innerHeight - box.bottom - 8
    const above = box.top - 8
    const openUp = below < 180 && above > below
    const available = Math.max(120, Math.min(300, openUp ? above : below))
    setRect({
      left: box.left,
      top: openUp ? Math.max(8, box.top - available - 4) : box.bottom + 4,
      width: box.width,
      maxHeight: available,
    })
  }

  useLayoutEffect(() => {
    if (!open || disabled) return
    measure()
  }, [open, disabled])

  useEffect(() => {
    if (!open || disabled) return
    const closeOutside = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (!target) return
      if (anchorRef.current?.contains(target) || panelRef.current?.contains(target)) return
      setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    const onViewportChange = () => measure()
    document.addEventListener('pointerdown', closeOutside, true)
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('scroll', onViewportChange, true)
    window.addEventListener('resize', onViewportChange)
    const panel = panelRef.current
    // 下拉挂在 body 上，阻止 pointerdown 传到 Dialog 的“外部点击关闭”监听。
    const stopBubble = (event: Event) => event.stopPropagation()
    panel?.addEventListener('pointerdown', stopBubble)
    return () => {
      document.removeEventListener('pointerdown', closeOutside, true)
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('scroll', onViewportChange, true)
      window.removeEventListener('resize', onViewportChange)
      panel?.removeEventListener('pointerdown', stopBubble)
    }
  }, [open, disabled])

  const choose = (next: string) => {
    onChange(next)
    setOpen(false)
  }

  return (
    <>
      <div ref={anchorRef} className="relative">
        <Input
          value={value}
          placeholder={placeholder}
          disabled={disabled}
          className="pr-14"
          autoComplete="off"
          onFocus={() => setOpen(true)}
          onClick={() => setOpen(true)}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setOpen(false)
            if (event.key === 'ArrowDown') {
              event.preventDefault()
              setOpen(true)
            }
          }}
          onChange={(event) => {
            onChange(event.target.value)
            setOpen(true)
          }}
        />
        {value && !disabled && (
          <button
            type="button"
            aria-label="清空"
            onMouseDown={(event) => event.preventDefault()}
            className="absolute right-7 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            onClick={() => {
              onChange('')
              setOpen(true)
            }}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
        <button
          type="button"
          aria-label="展开选项"
          disabled={disabled}
          onMouseDown={(event) => event.preventDefault()}
          className="absolute right-2 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:cursor-not-allowed"
          onClick={() => setOpen((current) => !current)}
        >
          <ChevronDown
            className={cn('h-3.5 w-3.5 transition-transform duration-200', open && 'rotate-180')}
          />
        </button>
      </div>
      {open && !disabled && rect && createPortal(
        <div
          ref={panelRef}
          className="fixed z-[100] box-border overflow-hidden rounded-md border border-border/60 bg-popover p-1 text-popover-foreground shadow-md"
          style={{ position: 'fixed', left: rect.left, top: rect.top, width: rect.width }}
        >
          {filtered.length > 0 ? (
            <div className="overflow-y-auto" style={{ maxHeight: rect.maxHeight - 8 }}>
              {filtered.map((option) => {
                const selected = option.value === value
                return (
                  <button
                    key={option.value}
                    type="button"
                    className={cn(
                      'flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm transition-colors hover:bg-accent hover:text-accent-foreground',
                      selected && 'bg-accent/70 text-accent-foreground',
                    )}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => choose(option.value)}
                  >
                    <Check
                      className={cn(
                        'h-3.5 w-3.5 shrink-0',
                        selected ? 'opacity-100' : 'opacity-0',
                      )}
                    />
                    <span className="min-w-0 flex-1 truncate" title={option.label ?? option.value}>
                      {option.value}
                      {option.label && option.label !== option.value && (
                        <span className="ml-1.5 text-xs text-muted-foreground">{option.label}</span>
                      )}
                    </span>
                  </button>
                )
              })}
            </div>
          ) : (
            <p className="px-2 py-2 text-xs text-muted-foreground">
              {value.trim() ? '没有匹配项，可直接使用当前输入' : '没有可选项，可直接输入'}
            </p>
          )}
        </div>,
        document.body,
      )}
    </>
  )
}

/* ---------------- 平台下拉 ---------------- */

interface PlatformSelectFieldProps {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

/** schema 的 GPlatformSelect：已知平台下拉 + 允许手输。 */
export function PlatformSelectField({
  value,
  onChange,
  placeholder = '留空表示任意平台',
  disabled,
}: PlatformSelectFieldProps) {
  const { tenants } = useChatTenants()
  const options = useMemo(() => {
    const platforms = new Set<string>()
    for (const item of tenants) {
      const parsed = splitTenant(item.tenant)
      if (parsed?.platform) platforms.add(parsed.platform)
    }
    return [...platforms].sort().map((platform) => ({ value: platform }))
  }, [tenants])
  return (
    <ComboboxField
      value={value}
      options={options}
      placeholder={placeholder}
      disabled={disabled}
      onChange={onChange}
    />
  )
}

/* ---------------- 会话目标下拉 ---------------- */

interface ChatTargetFieldProps {
  value: string
  platform?: string
  scene?: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

/** schema 的 GChatTarget：按平台/聊天类型过滤的会话 ID，允许手输。 */
export function ChatTargetField({
  value,
  platform = '',
  scene = '',
  onChange,
  placeholder = '留空表示整个平台',
  disabled,
}: ChatTargetFieldProps) {
  const { tenants } = useChatTenants()
  const previous = useRef({ platform, scene })

  useEffect(() => {
    const prev = previous.current
    if (prev.platform === platform && prev.scene === scene) return
    previous.current = { platform, scene }
    if (value) onChange('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [platform, scene])

  const options = useMemo(() => {
    const seen = new Set<string>()
    const list: Array<{ value: string; label: string }> = []
    for (const item of tenants) {
      const parsed = splitTenant(item.tenant)
      if (!parsed) continue
      if (platform && platform !== '*' && parsed.platform !== platform) continue
      if (scene && scene !== '*' && parsed.scene !== scene) continue
      if (!parsed.target || seen.has(parsed.target)) continue
      seen.add(parsed.target)
      list.push({
        value: parsed.target,
        label: platform && platform !== '*' ? parsed.target : `${parsed.target} · ${parsed.platform}`,
      })
    }
    if (value && !seen.has(value)) list.unshift({ value, label: value })
    return list
  }, [tenants, platform, scene, value])

  return (
    <ComboboxField
      value={value}
      options={options}
      placeholder={placeholder}
      disabled={disabled}
      onChange={onChange}
    />
  )
}

/* ---------------- 时间段 ---------------- */

interface TimeRangeFieldProps {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

function parseRange(value: string): { start: string; end: string } {
  const match = /^(\d{2}:\d{2})-(\d{2}:\d{2})$/.exec(value || '')
  return match ? { start: match[1], end: match[2] } : { start: '', end: '' }
}

/** schema 的 GTimeRange：起止时间，输出 HH:MM-HH:MM；留空表示全天。 */
export function TimeRangeField({
  value,
  onChange,
  placeholder = '不选按全天',
  disabled,
}: TimeRangeFieldProps) {
  const [start, setStart] = useState(() => parseRange(value).start)
  const [end, setEnd] = useState(() => parseRange(value).end)

  useEffect(() => {
    const parsed = parseRange(value)
    setStart(parsed.start)
    setEnd(parsed.end)
  }, [value])

  const updateStart = (next: string) => {
    setStart(next)
    if (next && end) onChange(`${next}-${end}`)
    else if (value) onChange('')
  }

  const updateEnd = (next: string) => {
    setEnd(next)
    if (start && next) onChange(`${start}-${next}`)
    else if (value) onChange('')
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="time"
        value={start}
        disabled={disabled}
        aria-label="开始时间"
        className="h-9 w-[7.5rem]"
        onChange={(event) => updateStart(event.target.value)}
      />
      <span className="text-xs text-muted-foreground">至</span>
      <Input
        type="time"
        value={end}
        disabled={disabled}
        aria-label="结束时间"
        className="h-9 w-[7.5rem]"
        onChange={(event) => updateEnd(event.target.value)}
      />
      {value ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          onClick={() => {
            setStart('')
            setEnd('')
            onChange('')
          }}
        >
          清除
        </Button>
      ) : (
        <span className="text-xs text-muted-foreground">{placeholder}</span>
      )}
    </div>
  )
}

/* ---------------- 数组输入 ---------------- */

interface ArrayInputFieldProps {
  value: unknown
  numeric: boolean
  onChange: (value: unknown[]) => void
  placeholder?: string
  disabled?: boolean
}

/** schema 的 GArrayInput：按原数组元素类型回写数字或字符串。 */
export function ArrayInputField({
  value,
  numeric,
  onChange,
  placeholder,
  disabled,
}: ArrayInputFieldProps) {
  const [error, setError] = useState('')
  const items = Array.isArray(value) ? value.map((item) => String(item)) : []

  const handleChange = (next: string[]) => {
    if (!numeric) {
      setError('')
      onChange(next)
      return
    }
    const invalid = next.find((item) => !/^-?\d+$/.test(item.trim()))
    if (invalid !== undefined) {
      setError(`「${invalid}」不是整数`)
      return
    }
    setError('')
    onChange(next.map((item) => Number(item.trim())))
  }

  return (
    <div className="space-y-1">
      <TagsInput
        value={items}
        onChange={handleChange}
        placeholder={placeholder ?? '输入后回车添加'}
        disabled={disabled}
      />
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  )
}

/* ---------------- 指定聊天要求 ---------------- */

const SCENE_LABELS: Record<string, string> = { group: '群聊', private: '私聊' }

interface PromptRule {
  platform: string
  target: string
  scene: string
  prompt: string
}

function parsePromptEntry(entry: string): PromptRule | null {
  const parts = entry.split(':')
  if (parts.length < 4) return null
  const platform = parts[0].trim()
  const target = parts[1].trim()
  const scene = parts[2].trim()
  const prompt = parts.slice(3).join(':').trim()
  if (!platform || !target || !prompt) return null
  if (scene !== 'group' && scene !== 'private') return null
  return { platform, target, scene, prompt }
}

function serializePromptRule(rule: PromptRule): string {
  return `${rule.platform.trim()}:${rule.target.trim()}:${rule.scene}:${rule.prompt.trim()}`
}

interface ChatPromptsFieldProps {
  value: unknown
  onChange: (value: string[]) => void
  disabled?: boolean
}

/** schema 的 GChatPrompts：结构化编辑「平台:会话:聊天类型:提示词」字符串数组。 */
export function ChatPromptsField({ value, onChange, disabled }: ChatPromptsFieldProps) {
  const list = Array.isArray(value) ? value.map((item) => String(item)) : []
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<number | null>(null)
  const [draft, setDraft] = useState<PromptRule>({
    platform: '',
    target: '',
    scene: '',
    prompt: '',
  })

  const openAdd = () => {
    if (disabled) return
    setEditing(null)
    setDraft({ platform: '', target: '', scene: 'group', prompt: '' })
    setOpen(true)
  }

  const openEdit = (index: number) => {
    if (disabled) return
    setEditing(index)
    const parsed = parsePromptEntry(list[index] ?? '')
    setDraft(
      parsed ?? { platform: '', target: '', scene: 'group', prompt: '' },
    )
    setOpen(true)
  }

  const remove = (index: number) => {
    if (disabled) return
    onChange(list.filter((_, itemIndex) => itemIndex !== index))
  }

  const save = () => {
    if (!draft.platform.trim() || !draft.scene || !draft.target.trim() || !draft.prompt.trim()) {
      toast.warning('平台、聊天类型、会话 ID 和提示词都要填')
      return
    }
    const serialized = serializePromptRule(draft)
    const next = list.slice()
    if (editing === null) {
      if (next.includes(serialized)) {
        toast.warning('已有相同的配置')
        return
      }
      next.push(serialized)
    } else {
      next[editing] = serialized
    }
    onChange(next)
    setOpen(false)
  }

  const titleOf = (raw: string) => {
    const rule = parsePromptEntry(raw)
    if (!rule) return raw
    return `${SCENE_LABELS[rule.scene] ?? rule.scene} ${rule.target}`
  }

  const summaryOf = (raw: string) => {
    const rule = parsePromptEntry(raw)
    return rule ? `${rule.platform} · ${rule.prompt}` : '格式无法识别，编辑后保存会修正'
  }

  return (
    <div className="space-y-2">
      <div className="space-y-2">
        {list.map((raw, index) => (
          <div
            key={`${index}-${raw}`}
            className={cn(
              'flex items-center justify-between gap-3 rounded-md border border-border/70 bg-muted/25 px-3 py-2',
              !disabled && 'hover:bg-muted/40',
            )}
          >
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="truncate text-sm text-foreground" title={titleOf(raw)}>
                {titleOf(raw)}
              </span>
              <span className="truncate text-xs text-muted-foreground" title={summaryOf(raw)}>
                {summaryOf(raw)}
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                disabled={disabled}
                aria-label="编辑"
                onClick={() => openEdit(index)}
              >
                <Pencil className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-7 w-7 text-destructive hover:text-destructive"
                disabled={disabled}
                aria-label="删除"
                onClick={() => remove(index)}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        ))}
        {list.length === 0 && <p className="text-xs text-muted-foreground">还没有配置项</p>}
      </div>
      <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={openAdd}>
        <Plus className="h-4 w-4" />
        添加聊天要求
      </Button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md" onOpenAutoFocus={(event) => event.preventDefault()}>
          <DialogHeader>
            <DialogTitle>{editing === null ? '添加聊天要求' : '编辑聊天要求'}</DialogTitle>
            <DialogDescription>
              按平台、聊天类型和会话选择，只对匹配的聊天追加这段提示词；保存到当前配置后仍需点击页面“保存”。
            </DialogDescription>
          </DialogHeader>
          <div className="max-h-[60vh] space-y-3 overflow-y-auto pr-1">
            <div className="space-y-1.5">
              <Label>
                平台 <span className="text-destructive">*</span>
              </Label>
              <PlatformSelectField
                value={draft.platform}
                placeholder="选择或输入平台"
                onChange={(next) => setDraft((prev) => ({ ...prev, platform: next }))}
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                聊天类型 <span className="text-destructive">*</span>
              </Label>
              <Select
                value={draft.scene}
                onValueChange={(next) => setDraft((prev) => ({ ...prev, scene: next, target: '' }))}
              >
                <SelectTrigger>
                  <SelectValue placeholder="选择聊天类型" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="group">群聊</SelectItem>
                  <SelectItem value="private">私聊</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>
                会话 ID <span className="text-destructive">*</span>
              </Label>
              <ChatTargetField
                value={draft.target}
                platform={draft.platform}
                scene={draft.scene}
                placeholder="选择或输入会话 ID"
                onChange={(next) => setDraft((prev) => ({ ...prev, target: next }))}
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                提示词 <span className="text-destructive">*</span>
              </Label>
              <Textarea
                rows={4}
                value={draft.prompt}
                placeholder="只追加给匹配聊天的回复要求"
                onChange={(event) => setDraft((prev) => ({ ...prev, prompt: event.target.value }))}
              />
            </div>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              取消
            </Button>
            <Button type="button" onClick={save}>
              保存
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
