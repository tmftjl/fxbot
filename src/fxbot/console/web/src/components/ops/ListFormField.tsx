import { useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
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
import { cn } from '@/lib/utils'
import type { SchemaItem } from '@/lib/api/ops'
import { SchemaForm } from './SchemaForm'
import {
  emptySchemaValue,
  isRecord,
  schemaOptionLabel,
  type ConfigObject,
} from './schema'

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

interface ListFormFieldProps {
  schemas: SchemaItem[]
  value: unknown
  onChange: (value: unknown) => void
  titleField?: string
  addLabel?: string
  disabled?: boolean
}

/** schema 的 GListForm：对象数组的增删改，行内用弹窗编辑嵌套字段。 */
export function ListFormField({
  schemas,
  value,
  onChange,
  titleField = '',
  addLabel = '添加',
  disabled,
}: ListFormFieldProps) {
  const list = Array.isArray(value) ? value.filter(isRecord) : []
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<number | null>(null)
  const [draft, setDraft] = useState<ConfigObject>({})

  const openAdd = () => {
    if (disabled) return
    setEditing(null)
    setDraft(initialRecord(schemas))
    setOpen(true)
  }

  const openEdit = (index: number) => {
    if (disabled) return
    setEditing(index)
    setDraft({ ...list[index] })
    setOpen(true)
  }

  const remove = (index: number) => {
    if (disabled) return
    onChange(list.filter((_, itemIndex) => itemIndex !== index))
  }

  const save = () => {
    const invalid = validateRequired(schemas, draft)
    if (invalid) {
      toast.warning(invalid)
      return
    }
    const next = list.slice()
    if (editing === null) next.push(draft)
    else next[editing] = draft
    onChange(next)
    setOpen(false)
  }

  const titleOf = (item: ConfigObject, index: number) => {
    if (titleField) {
      const schema = schemas.find((row) => row.field === titleField)
      const label = schema
        ? schemaOptionLabel(schema, item[titleField])
        : String(item[titleField] ?? '')
      if (label) return label
    }
    // 旧版规则可能只有 tenant 字段，没有 schema 里的 platform/item_id。
    const legacy = typeof item.tenant === 'string' ? item.tenant.trim() : ''
    return legacy || `第 ${index + 1} 项`
  }

  const summaryOf = (item: ConfigObject) => {
    const parts: string[] = []
    for (const schema of schemas) {
      if (!schema.field || schema.field === titleField) continue
      const label = schemaOptionLabel(schema, item[schema.field])
      if (label) parts.push(`${schema.label} ${label}`)
    }
    return parts.join(' · ')
  }

  return (
    <div className="space-y-2">
      <div className="space-y-2">
        {list.map((item, index) => (
          <div
            key={index}
            className={cn(
              'flex items-center justify-between gap-3 rounded-md border border-border/70 bg-muted/25 px-3 py-2',
              !disabled && 'hover:bg-muted/40',
            )}
          >
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="truncate text-sm text-foreground" title={titleOf(item, index)}>
                {titleOf(item, index)}
              </span>
              {summaryOf(item) && (
                <span className="truncate text-xs text-muted-foreground" title={summaryOf(item)}>
                  {summaryOf(item)}
                </span>
              )}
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
        {addLabel}
      </Button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md" onOpenAutoFocus={(event) => event.preventDefault()}>
          <DialogHeader>
            <DialogTitle>{editing === null ? addLabel : '编辑配置项'}</DialogTitle>
            <DialogDescription>
              修改嵌套字段后保存到当前配置，仍需点击页面“保存”写入后端。
            </DialogDescription>
          </DialogHeader>
          <div className="max-h-[60vh] overflow-y-auto pr-1">
            <SchemaForm
              schemas={schemas}
              values={draft}
              onChange={setDraft}
              columns={1}
              disabled={disabled}
            />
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
