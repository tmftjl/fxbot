export async function copyText(value: string): Promise<boolean> {
  if (navigator.clipboard?.writeText && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(value)
      return true
    } catch {
      // Clipboard API 可能因权限或聚焦状态失败，继续走 execCommand 降级
    }
  }

  const previousActive =
    document.activeElement instanceof HTMLElement ? document.activeElement : null
  // 必须挂进 Radix FocusScope 自己的容器（菜单 role="menu" / 弹窗 role="dialog"），
  // 挂到 body 或 popper 外层 wrapper 都会被焦点陷阱抢回焦点，execCommand 假成功
  const container =
    previousActive?.closest('[role="dialog"], [role="alertdialog"], [role="menu"]') ??
    document.body

  const textarea = document.createElement('textarea')
  textarea.value = value
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.left = '-9999px'
  textarea.style.top = '-9999px'
  textarea.style.opacity = '0'
  container.appendChild(textarea)

  try {
    textarea.focus({ preventScroll: true })
    textarea.select()
    textarea.setSelectionRange(0, value.length)
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    container.removeChild(textarea)
    previousActive?.focus({ preventScroll: true })
  }
}

async function toPngBlob(blob: Blob): Promise<Blob> {
  if (blob.type === 'image/png') return blob
  const bitmap = await createImageBitmap(blob)
  try {
    const canvas = document.createElement('canvas')
    canvas.width = bitmap.width
    canvas.height = bitmap.height
    const context = canvas.getContext('2d')
    if (!context) throw new Error('canvas unavailable')
    context.drawImage(bitmap, 0, 0)
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (result) => (result ? resolve(result) : reject(new Error('png encode failed'))),
        'image/png',
      )
    })
  } finally {
    bitmap.close()
  }
}

export async function copyImage(src: string): Promise<boolean> {
  if (!window.isSecureContext || !navigator.clipboard?.write || typeof ClipboardItem === 'undefined') {
    return false
  }
  try {
    const response = await fetch(src)
    if (!response.ok) return false
    const raw = await response.blob()
    if (!raw.type.startsWith('image/')) return false
    const png = await toPngBlob(raw)
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })])
    return true
  } catch {
    return false
  }
}
