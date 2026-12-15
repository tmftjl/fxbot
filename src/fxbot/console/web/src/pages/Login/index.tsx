import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { KeyRound, Loader2, LogIn, RefreshCw, ShieldAlert } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { getApiErrorMessage, isBackendUnreachable } from '@/lib/api/client'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ThemeMenu } from '@/components/layout/ThemeMenu'

function resolveRedirectTarget(state: unknown): string {
  if (state && typeof state === 'object' && 'from' in state) {
    const from = (state as { from?: unknown }).from
    if (typeof from === 'string' && from && from !== '/login') return from
  }
  return '/home'
}

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { status, profile, error, login, changePassword, refresh } = useAuth()

  const redirectTarget = resolveRedirectTarget(location.state)

  // status 是唯一跳转依据：login()/changePassword() 返回时 profile 可能仍在刷新。
  useEffect(() => {
    if (status === 'authenticated' && profile && !profile.must_change_password) {
      navigate(redirectTarget, { replace: true })
    }
  }, [status, profile, navigate, redirectTarget])

  let content: ReactNode

  if (status === 'loading') {
    content = (
      <Card>
        <CardContent className="flex flex-col items-center justify-center gap-3 px-4 py-12 sm:px-6 sm:py-12">
          <Loader2 className="h-6 w-6 animate-spin text-primary" />
          <p className="text-sm text-muted-foreground">正在验证登录状态…</p>
        </CardContent>
      </Card>
    )
  } else if (status === 'error') {
    const unreachable = isBackendUnreachable(error)
    content = (
      <Card>
        <CardHeader>
          <CardTitle>无法进入控制台</CardTitle>
          <CardDescription>读取账户信息失败</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Alert variant="destructive">
            <ShieldAlert className="h-4 w-4" />
            <AlertTitle>{unreachable ? '后端不可达' : '请求失败'}</AlertTitle>
            <AlertDescription>
              {getApiErrorMessage(error, '无法读取账户信息，请稍后重试')}
              {unreachable && (
                <span className="mt-1 block">请确认 FxBot 后端服务已启动，再点击重试。</span>
              )}
            </AlertDescription>
          </Alert>
          <Button className="w-full" onClick={() => void refresh()}>
            <RefreshCw className="h-4 w-4" />
            重试连接
          </Button>
        </CardContent>
      </Card>
    )
  } else if (status === 'authenticated' && profile?.must_change_password) {
    content = (
      <ChangePasswordCard username={profile.username} onSubmit={changePassword} />
    )
  } else if (status === 'authenticated') {
    content = (
      <Card>
        <CardContent className="flex flex-col items-center justify-center gap-3 px-4 py-12 sm:px-6 sm:py-12">
          <Loader2 className="h-6 w-6 animate-spin text-primary" />
          <p className="text-sm text-muted-foreground">正在进入控制台…</p>
        </CardContent>
      </Card>
    )
  } else {
    content = <LoginCard onSubmit={login} />
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center px-4 py-10">
      <div className="app-background" aria-hidden="true" />
      <div className="absolute right-3 top-3">
        <ThemeMenu collapsed />
      </div>
      <div className="relative w-full max-w-md">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 flex h-14 w-14 items-center justify-center overflow-hidden rounded-full border-2 border-[#3b5bdb] bg-transparent">
            <img
              src={`${import.meta.env.BASE_URL}logo.png`}
              alt="FxBot"
              className="h-full w-full rounded-full object-cover"
            />
          </div>
          <h1 className="text-2xl font-bold tracking-tight">FxBot 控制台</h1>
          <p className="mt-1 text-sm text-muted-foreground">登录以管理机器人、配置与运行状态</p>
        </div>
        {content}
        <p className="mt-6 text-center text-xs text-muted-foreground">FxBot · 运维与 AI 控制台</p>
      </div>
    </div>
  )
}

function LoginCard({ onSubmit }: { onSubmit: (username: string, password: string) => Promise<void> }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!username.trim() || !password) {
      setFormError('请输入用户名和密码')
      return
    }
    setFormError(null)
    setSubmitting(true)
    try {
      await onSubmit(username.trim(), password)
      // 成功后由 AuthContext 的 status 驱动跳转，这里只结束提交态。
    } catch (submitError) {
      const message = getApiErrorMessage(submitError, '登录失败，请检查用户名或密码')
      setFormError(isBackendUnreachable(submitError) ? `${message}（请确认后端服务已启动）` : message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>登录</CardTitle>
        <CardDescription>使用控制台账户登录</CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit}>
        <CardContent className="space-y-4">
          {formError && (
            <Alert variant="destructive">
              <ShieldAlert className="h-4 w-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="login-username">用户名</Label>
            <Input
              id="login-username"
              value={username}
              autoFocus
              autoComplete="username"
              placeholder="请输入用户名"
              disabled={submitting}
              onChange={(event) => setUsername(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="login-password">密码</Label>
            <Input
              id="login-password"
              type="password"
              value={password}
              autoComplete="current-password"
              placeholder="请输入密码"
              disabled={submitting}
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}
            {submitting ? '登录中…' : '登录'}
          </Button>
        </CardContent>
      </form>
    </Card>
  )
}

function ChangePasswordCard({
  username,
  onSubmit,
}: {
  username: string
  onSubmit: (oldPassword: string, newPassword: string) => Promise<void>
}) {
  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!oldPassword || !newPassword) {
      setFormError('请填写当前密码和新密码')
      return
    }
    if (newPassword !== confirmPassword) {
      setFormError('两次输入的新密码不一致')
      return
    }
    setFormError(null)
    setSubmitting(true)
    try {
      await onSubmit(oldPassword, newPassword)
      // 成功后 Token 轮换，AuthContext 会重新拉取资料并按 status 跳转。
    } catch (submitError) {
      const message = getApiErrorMessage(submitError, '修改密码失败')
      setFormError(isBackendUnreachable(submitError) ? `${message}（请确认后端服务已启动）` : message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="mb-1 flex h-9 w-9 items-center justify-center rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400">
          <KeyRound className="h-5 w-5" />
        </div>
        <CardTitle>首次登录需要修改密码</CardTitle>
        <CardDescription>
          账户 {username} 仍在使用初始密码，为安全起见请先设置新密码。
        </CardDescription>
      </CardHeader>
      <form onSubmit={handleSubmit}>
        <CardContent className="space-y-4">
          {formError && (
            <Alert variant="destructive">
              <ShieldAlert className="h-4 w-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="change-old">当前密码</Label>
            <Input
              id="change-old"
              type="password"
              value={oldPassword}
              autoComplete="current-password"
              placeholder="请输入当前密码"
              disabled={submitting}
              onChange={(event) => setOldPassword(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="change-new">新密码</Label>
            <Input
              id="change-new"
              type="password"
              value={newPassword}
              autoComplete="new-password"
              placeholder="请输入新密码"
              disabled={submitting}
              onChange={(event) => setNewPassword(event.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="change-confirm">确认新密码</Label>
            <Input
              id="change-confirm"
              type="password"
              value={confirmPassword}
              autoComplete="new-password"
              placeholder="请再次输入新密码"
              disabled={submitting}
              onChange={(event) => setConfirmPassword(event.target.value)}
            />
          </div>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
            {submitting ? '提交中…' : '修改密码并进入控制台'}
          </Button>
        </CardContent>
      </form>
    </Card>
  )
}
