import { useState } from 'react'
import { Loader2, Save } from 'lucide-react'
import { toast } from 'sonner'

import { Alert, AlertDescription } from '@/components/ui/alert'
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
import { TabButtonGroup } from '@/components/ui/TabButtonGroup'
import { Textarea } from '@/components/ui/textarea'
import { getApiErrorMessage } from '@/lib/api/client'
import { aiPersonaApi } from '@/lib/api/ai'
import {
  buildPersonaText,
  emptyPersonaFields,
  parsePersona,
  type PersonaFields,
} from './personaText'

interface PersonaDialogProps {
  open: boolean
  editingKey: string | null
  initialDesc: string
  onOpenChange: (open: boolean) => void
  onSaved: () => Promise<void> | void
}

export function PersonaDialog({
  open,
  editingKey,
  initialDesc,
  onOpenChange,
  onSaved,
}: PersonaDialogProps) {
  const parsed = editingKey ? parsePersona(initialDesc) : { fields: emptyPersonaFields(), raw: false }
  const [key, setKey] = useState(editingKey ?? '')
  const [fields, setFields] = useState<PersonaFields>(parsed.fields)
  const [rawMode] = useState(parsed.raw)
  const [activeSection, setActiveSection] = useState('personality')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const updateField = (name: keyof PersonaFields, value: string) => {
    setFields((prev) => ({ ...prev, [name]: value }))
  }

  const submit = async () => {
    const name = (editingKey ?? key).trim()
    if (!name) {
      setError('请输入人格名称')
      return
    }
    if (rawMode && !fields.personality.trim()) {
      setError('人格内容不能为空')
      return
    }
    if (
      !rawMode &&
      !fields.personality.trim() &&
      !fields.behavior_style.trim() &&
      !fields.reply_style.trim()
    ) {
      setActiveSection('personality')
      setError('请至少填写一段人格内容')
      return
    }
    const desc = rawMode ? fields.personality.trim() : buildPersonaText(fields)
    setSaving(true)
    setError(null)
    try {
      const response = editingKey
        ? await aiPersonaApi.update(editingKey, desc)
        : await aiPersonaApi.create(name, desc)
      toast.success(response.message || (editingKey ? '人格已保存' : '人格已创建'))
      onOpenChange(false)
      await onSaved()
    } catch (submitError) {
      setError(getApiErrorMessage(submitError, '保存人格失败'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (!saving ? onOpenChange(next) : undefined)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{editingKey ? `编辑人格 · ${editingKey}` : '新建人格'}</DialogTitle>
          <DialogDescription>
            人格按「人格特征 / 行为风格 / 回复风格」组织；名称创建后不可修改。
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <div className="space-y-1.5">
          <Label htmlFor="persona-key">名称</Label>
          <Input
            id="persona-key"
            value={key}
            disabled={Boolean(editingKey)}
            placeholder="例如：猫娘"
            onChange={(event) => setKey(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            {editingKey ? '名称创建后不可修改。' : '名称同时作为文件名，不能包含 / \\ : * ? " < > |。'}
          </p>
        </div>

        {rawMode ? (
          <div className="space-y-1.5">
            <Label htmlFor="persona-raw">人格原文</Label>
            <Textarea
              id="persona-raw"
              rows={16}
              value={fields.personality}
              placeholder="按原文编辑人格文件…"
              onChange={(event) => updateField('personality', event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              该文件包含自定义小节，拆不成三段，保存时按原文写回。
            </p>
          </div>
        ) : (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="persona-intro">身份介绍</Label>
              <Textarea
                id="persona-intro"
                rows={2}
                value={fields.intro}
                placeholder="可留空，例如：你的名字是雪球。"
                onChange={(event) => updateField('intro', event.target.value)}
              />
            </div>
            <div className="space-y-2">
              <TabButtonGroup
                value={activeSection}
                onValueChange={setActiveSection}
                className="grid w-full grid-cols-3"
                options={[
                  { value: 'personality', label: '人格特征' },
                  { value: 'behavior_style', label: '行为风格' },
                  { value: 'reply_style', label: '回复风格' },
                ]}
              />
              {activeSection === 'personality' && (
                <div className="space-y-1.5">
                  <Textarea
                    rows={10}
                    value={fields.personality}
                    placeholder="她是谁、性格、背景和喜好…"
                    onChange={(event) => updateField('personality', event.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">
                    {fields.personality.length} 字 · 对应 MaiBot 的 personality
                  </p>
                </div>
              )}
              {activeSection === 'behavior_style' && (
                <div className="space-y-1.5">
                  <Textarea
                    rows={10}
                    value={fields.behavior_style}
                    placeholder="如何观察局面、何时参与、如何保持人设…"
                    onChange={(event) => updateField('behavior_style', event.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">
                    {fields.behavior_style.length} 字 · 只影响 Planner 的思考与决策，不改变回复正文
                  </p>
                </div>
              )}
              {activeSection === 'reply_style' && (
                <div className="space-y-1.5">
                  <Textarea
                    rows={10}
                    value={fields.reply_style}
                    placeholder="句子长短、语气、口头习惯和禁忌…"
                    onChange={(event) => updateField('reply_style', event.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">
                    {fields.reply_style.length} 字 · 对应 MaiBot 的 reply_style
                  </p>
                </div>
              )}
            </div>
          </>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            取消
          </Button>
          <Button onClick={() => void submit()} disabled={saving}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? '保存中…' : '保存'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
