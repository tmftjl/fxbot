import { useState } from 'react'
import { Plus, X } from 'lucide-react'
import { toast } from 'sonner'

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
import type { SchemaItem } from '@/lib/api/ops'
import { SchemaForm } from './SchemaForm'
import { emptySchemaValue, isRecord, type ConfigObject } from './schema'

function initialRecord(schemas: SchemaItem[]): ConfigObject {
  const data: ConfigObject = {}
  for (const schema of schemas) {
    if (!schema.field) continue
    const value = emptySchemaValue(schema)
    if (value !== undefined) data[schema.field] = value
  }
  return data
}

function validateRequired(schemas: SchemaItem[], record: ConfigObject): string | null {
  for (const schema of schemas) {
    if (!schema.required || !schema.field) continue
    const value = record[schema.field]
    if (value === undefined || value === null || value === '') {
      return `${schema.label}不能为空`
    }
    if (Array.isArray(value) && value.length === 0) return `${schema.label}不能为空`
  }
  return null
}

interface KeyedFormFieldProps {
  schemas: SchemaItem[]
  value: unknown
  onChange: (value: unknown) => void
  keyField?: string
  title?: string
  disabled?: boolean
}

/** schema 的 GSubForm：以唯一标识为键的对象映射编辑。 */
export function KeyedFormField({
  schemas,
  value,
  onChange,
  title = '编辑',
  disabled,
}: KeyedFormFieldProps) {
  const map: ConfigObject = isRecord(value) ? value : {}
  const items = Object.entries(map).map(([key, item]) => ({
    key,
    data: isRecord(item) ? item : { value: item },
  }))

  const [open, setOpen] = useState(false)
  const [editingKey, setEditingKey] = useState<string | null>(null)
  const [draftKey, setDraftKey] = useState('')
  const [draft, setDraft] = useState<ConfigObject>({})

  const openAdd = () => {
    if (disabled) return
    setEditingKey(null)
    setDraftKey('')
    setDraft(initialRecord(schemas))
    setOpen(true)
  }

  const openEdit = (key: string) => {
    if (disabled) return
    const item = map[key]
    setEditingKey(key)
    setDraftKey(key)
    setDraft(isRecord(item) ? { ...item } : {})
    setOpen(true)
  }

  const remove = (key: string) => {
    if (disabled) return
    const next: ConfigObject = { ...map }
    delete next[key]
    onChange(next)
  }

  const save = () => {
    const key = draftKey.trim()
    if (!key) {
      toast.warning('请输入标识名称')
      return
    }
    if (editingKey === null && map[key] !== undefined) {
      toast.warning('该标识已存在')
      return
    }
    const invalid = validateRequired(schemas, draft)
    if (invalid) {
      toast.warning(invalid)
      return
    }
    const next: ConfigObject = { ...map }
    if (editingKey !== null && editingKey !== key) delete next[editingKey]
    next[key] = draft
    onChange(next)
    setOpen(false)
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {items.map((item) => (
          <span
            key={item.key}
            className="inline-flex max-w-full items-center gap-1 rounded-md border border-border/70 bg-muted/30 px-2 py-1 text-xs"
          >
            <button
              type="button"
              className="max-w-[14rem] truncate font-medium hover:text-primary disabled:cursor-not-allowed"
              title={item.key}
              disabled={disabled}
              onClick={() => openEdit(item.key)}
            >
              {item.key}
            </button>
            <button
              type="button"
              className="shrink-0 rounded-sm text-muted-foreground hover:text-destructive disabled:cursor-not-allowed"
              aria-label={`删除 ${item.key}`}
              disabled={disabled}
              onClick={() => remove(item.key)}
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        {items.length === 0 && <p className="text-xs text-muted-foreground">还没有配置项</p>}
      </div>
      <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={openAdd}>
        <Plus className="h-4 w-4" />
        添加
      </Button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md" onOpenAutoFocus={(event) => event.preventDefault()}>
          <DialogHeader>
            <DialogTitle>
              {editingKey === null ? title : `编辑 - ${editingKey}`}
            </DialogTitle>
            <DialogDescription>
              标识名称作为对象键；修改后仍需点击页面“保存”写入后端。
            </DialogDescription>
          </DialogHeader>
          <div className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
            <div className="space-y-1.5">
              <Label htmlFor="ops-keyed-form-key">
                标识名称 <span className="text-destructive">*</span>
              </Label>
              <Input
                id="ops-keyed-form-key"
                value={draftKey}
                placeholder="请输入唯一标识"
                disabled={editingKey !== null}
                onChange={(event) => setDraftKey(event.target.value)}
              />
            </div>
            <SchemaForm schemas={schemas} values={draft} onChange={setDraft} columns={1} />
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
