import { SchemaForm } from '@/components/ops/SchemaForm'
import type { SchemaItem } from '@/lib/api/ops'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { ConfigCard } from '@/lib/api/ai'

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function cloneValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map((item) => cloneValue(item))
  if (isPlainObject(value)) {
    const next: Record<string, unknown> = {}
    for (const [key, item] of Object.entries(value)) next[key] = cloneValue(item)
    return next
  }
  return value
}

/** 读取点号路径；缺失返回 undefined。 */
export function getPathValue(source: unknown, path: string): unknown {
  let current: unknown = source
  for (const part of path.split('.')) {
    if (!isPlainObject(current)) return undefined
    current = current[part]
  }
  return current
}

/** 不可变写入点号路径，返回新的根对象。 */
export function setPathValue(
  source: Record<string, unknown>,
  path: string,
  value: unknown,
): Record<string, unknown> {
  const parts = path.split('.')
  const root = cloneValue(source) as Record<string, unknown>
  let current = root
  for (const part of parts.slice(0, -1)) {
    const existing = current[part]
    const next = isPlainObject(existing) ? (cloneValue(existing) as Record<string, unknown>) : {}
    current[part] = next
    current = next
  }
  current[parts[parts.length - 1]] = value
  return root
}

interface ConfigCardFormProps {
  card: ConfigCard
  data: Record<string, unknown>
  onChange: (next: Record<string, unknown>) => void
  columns?: 1 | 2 | 3 | 4
}

/** 动态 schema 卡片：字段与值均相对于卡片自身的配置对象，复杂组件复用 ops 结构化编辑器。 */
export function ConfigCardForm({ card, data, onChange, columns = 2 }: ConfigCardFormProps) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">{card.title}</CardTitle>
        {card.desc && <CardDescription>{card.desc}</CardDescription>}
      </CardHeader>
      <CardContent>
        <SchemaForm
          schemas={card.schemas as unknown as SchemaItem[]}
          values={data}
          onChange={onChange}
          columns={columns}
        />
      </CardContent>
    </Card>
  )
}
