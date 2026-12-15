export interface PersonaFields {
  intro: string
  personality: string
  behavior_style: string
  reply_style: string
}

export interface ParsedPersona {
  fields: PersonaFields
  raw: boolean
}

const SECTION_KEYS: Record<string, 'personality' | 'behavior_style' | 'reply_style'> = {
  人格特征: 'personality',
  行为风格: 'behavior_style',
  回复风格: 'reply_style',
}

export function emptyPersonaFields(): PersonaFields {
  return { intro: '', personality: '', behavior_style: '', reply_style: '' }
}

/** 按 MaiBot 的三段小节解析人格；无法拆分时按原文编辑。 */
export function parsePersona(text: string): ParsedPersona {
  const matches = [...text.matchAll(/^#{1,6}[ \t]+(.+?)[ \t]*$/gm)]
  if (!matches.length) {
    return { fields: { ...emptyPersonaFields(), personality: text.trim() }, raw: false }
  }
  const fields = { ...emptyPersonaFields(), intro: text.slice(0, matches[0].index ?? 0).trim() }
  const seen = new Set<string>()
  for (let index = 0; index < matches.length; index += 1) {
    const key = SECTION_KEYS[matches[index][1].trim()]
    if (!key || seen.has(key)) {
      return { fields: { ...emptyPersonaFields(), personality: text.trim() }, raw: true }
    }
    seen.add(key)
    const start = (matches[index].index ?? 0) + matches[index][0].length
    const end = matches[index + 1]?.index ?? text.length
    fields[key] = text.slice(start, end).trim()
  }
  return { fields, raw: false }
}

export function buildPersonaText(fields: PersonaFields): string {
  const parts: string[] = []
  if (fields.intro.trim()) parts.push(fields.intro.trim())
  if (fields.personality.trim()) parts.push(`## 人格特征\n${fields.personality.trim()}`)
  if (fields.behavior_style.trim()) parts.push(`## 行为风格\n${fields.behavior_style.trim()}`)
  if (fields.reply_style.trim()) parts.push(`## 回复风格\n${fields.reply_style.trim()}`)
  return parts.join('\n\n')
}

export function personaPreview(text: string): string {
  return text
    .replace(/^#{1,6}[ \t]+.*$/gm, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}
