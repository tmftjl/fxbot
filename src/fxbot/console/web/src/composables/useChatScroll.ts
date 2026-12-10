import { nextTick, onUnmounted, ref, watch, type Ref } from 'vue'

export interface ReadingPosition {
  bottom: boolean
  top: number
  anchor?: number
  offset?: number
}

export function useChatScroll(root: Ref<HTMLElement | undefined>) {
  const pinned = ref(true)
  const unread = ref(0)
  let generation = 0
  let frame = 0
  let observer: ResizeObserver | undefined
  let disposed = false
  let dragging = false
  let jumping = false
  let programmaticTop: number | null = null
  let reading: ReadingPosition = { bottom: true, top: 0 }

  function capture(): ReadingPosition {
    const box = root.value
    if (!box) return reading
    const edge = box.getBoundingClientRect().top
    const rows = box.querySelectorAll<HTMLElement>('[data-message-id]')
    let left = 0
    let right = rows.length
    while (left < right) {
      const middle = (left + right) >>> 1
      if (rows[middle]!.getBoundingClientRect().bottom <= edge) left = middle + 1
      else right = middle
    }
    const row = rows[left]
    reading = { bottom: pinned.value, top: box.scrollTop,
      anchor: row ? Number(row.dataset.messageId) : undefined,
      offset: row ? row.getBoundingClientRect().top - edge : undefined }
    return reading
  }

  function apply(position: ReadingPosition) {
    const box = root.value
    if (!box) return
    const oldTop = box.scrollTop
    if (position.bottom) box.scrollTop = box.scrollHeight
    else {
      const row = position.anchor === undefined ? null :
        box.querySelector<HTMLElement>(`[data-message-id="${position.anchor}"]`)
      if (row) box.scrollTop += row.getBoundingClientRect().top - box.getBoundingClientRect().top - (position.offset ?? 0)
      else box.scrollTop = position.top
    }
    if (Math.abs(oldTop - box.scrollTop) > 0.5) programmaticTop = box.scrollTop
  }

  function schedule() {
    if (frame || dragging || jumping || disposed) return
    const version = generation
    frame = requestAnimationFrame(() => {
      frame = 0
      if (version !== generation) return
      apply(pinned.value ? { bottom: true, top: 0 } : reading)
    })
  }

  async function restore(position?: ReadingPosition) {
    cancelAnimationFrame(frame)
    frame = 0
    jumping = false
    const version = ++generation
    reading = position ?? { bottom: true, top: 0 }
    pinned.value = reading.bottom
    unread.value = 0
    await nextTick()
    if (version !== generation) return
    apply(reading)
    schedule()
  }

  function intent() {
    jumping = false
    ++generation
    cancelAnimationFrame(frame)
    frame = 0
    programmaticTop = null
    pinned.value = false
    capture()
  }

  function jumpTo(element: HTMLElement) {
    const box = root.value
    if (!box) return
    const version = ++generation
    cancelAnimationFrame(frame)
    frame = 0
    programmaticTop = null
    pinned.value = false
    jumping = true
    capture()
    let timer = 0
    const done = () => {
      if (version !== generation || !jumping) return
      jumping = false
      window.clearTimeout(timer)
      box.removeEventListener('scrollend', done)
      capture()
      schedule()
    }
    timer = window.setTimeout(done, 700)
    box.addEventListener('scrollend', done, { once: true })
    element.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }

  function onScroll() {
    const box = root.value
    if (!box) return
    if (jumping) {
      capture()
      return
    }
    if (programmaticTop !== null && Math.abs(box.scrollTop - programmaticTop) <= 1) {
      programmaticTop = null
      return
    }
    // 只忽略确实到达程序目标的事件；真实滚动会取消待执行的定位。
    if (frame || programmaticTop !== null) intent()
    reconcileBottom()
    capture()
  }

  function reconcileBottom() {
    const box = root.value
    if (box && box.scrollHeight - box.scrollTop - box.clientHeight <= 4) {
      pinned.value = true
      unread.value = 0
    }
  }

  function onKeydown(event: KeyboardEvent) {
    const box = root.value
    if (event.defaultPrevented || !box || event.target !== box || event.ctrlKey || event.metaKey || event.altKey) return
    const upward = ['ArrowUp', 'PageUp', 'Home'].includes(event.key) || (event.key === ' ' && event.shiftKey)
    const downward = ['ArrowDown', 'PageDown', 'End', ' '].includes(event.key)
    if (upward && box.scrollTop > 0) intent()
    else if (downward && box.scrollHeight - box.scrollTop - box.clientHeight > 4) intent()
  }

  function onWheel(event: WheelEvent) {
    if (event.ctrlKey || event.shiftKey || event.deltaX || !event.deltaY) return
    const box = root.value
    if (!box) return
    if ((event.deltaY < 0 && box.scrollTop <= 0) ||
        (event.deltaY > 0 && box.scrollHeight - box.scrollTop - box.clientHeight <= 4)) return
    intent()
    // 只增强离散滚轮；高精度触控板的像素增量保持原生。
    if (event.deltaMode === 1 || (event.deltaMode === 0 && Math.abs(event.deltaY) >= 100 && event.deltaY % 100 === 0)) {
      event.preventDefault()
      box.scrollTop += event.deltaY * (event.deltaMode === 1 ? 28 : 1.65)
    }
  }

  function onPointer(event: PointerEvent) {
    const box = root.value
    if (box && (event.pointerType === 'touch' || event.clientX >= box.getBoundingClientRect().right - 16)) {
      dragging = true
      intent()
      window.addEventListener('pointerup', endDrag, { once: true })
      window.addEventListener('pointercancel', endDrag, { once: true })
    }
  }

  function endDrag() {
    window.removeEventListener('pointerup', endDrag)
    window.removeEventListener('pointercancel', endDrag)
    dragging = false
    reconcileBottom()
    capture()
    schedule()
  }

  function changed(added = 0) {
    if (!pinned.value) unread.value += added
    schedule()
  }

  function beforeLayout() {
    if (!frame) capture()
    schedule()
  }

  function afterLayout() { schedule() }

  const stop = watch(root, async (element) => {
    observer?.disconnect()
    await nextTick()
    if (disposed || !element || element !== root.value) return
    observer = new ResizeObserver(schedule)
    observer.observe(element)
    const content = element.querySelector('.message-content')
    if (content) observer.observe(content)
    schedule()
  }, { flush: 'post' })

  onUnmounted(() => {
    disposed = true
    stop()
    observer?.disconnect()
    cancelAnimationFrame(frame)
    window.removeEventListener('pointerup', endDrag)
    window.removeEventListener('pointercancel', endDrag)
  })

  return { pinned, unread, capture, restore, intent, jumpTo, onScroll, onWheel, onPointer, onKeydown, changed,
    bottom: () => restore({ bottom: true, top: 0 }), beforeLayout, afterLayout, layoutChanged: schedule }
}
