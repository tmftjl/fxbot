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
  // 挂到当前弹层容器内，避免 Radix FocusScope 把焦点抢走导致 execCommand 假成功
  const container =
    previousActive?.closest(
      '[role="dialog"], [role="alertdialog"], [data-radix-popper-content-wrapper]',
    ) ?? document.body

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
