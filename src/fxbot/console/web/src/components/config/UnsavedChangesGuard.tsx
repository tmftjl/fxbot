import { useEffect } from 'react'
import { useBlocker } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { ConfirmDialog } from '@/components/ai/ConfirmDialog'

export function UnsavedChangesGuard({ dirty }: { dirty: boolean }) {
  const { status } = useAuth()
  const enabled = dirty && status === 'authenticated'
  const blocker = useBlocker(enabled)

  useEffect(() => {
    if (!enabled) return
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [enabled])

  return (
    <ConfirmDialog
      open={blocker.state === 'blocked'}
      onOpenChange={(open) => { if (!open && blocker.state === 'blocked') blocker.reset() }}
      title="放弃未保存的修改？"
      description="离开当前页面会丢弃草稿。"
      confirmLabel="放弃并离开"
      onConfirm={() => { if (blocker.state === 'blocked') blocker.proceed() }}
    />
  )
}
