import { lazy, type ComponentType, type LazyExoticComponent } from 'react'
import { createHashRouter, createRoutesFromElements, Navigate, Route, RouterProvider, useLocation } from 'react-router-dom'

import { AppLayout } from '@/components/layout/AppLayout'
import { PageSpinner } from '@/components/layout/PageSpinner'
import { useAuth } from '@/contexts/AuthContext'
import LoginPage from '@/pages/Login'
import { CONSOLE_ROUTES } from '@/router/routes'

function RequireAuth() {
  const { status, profile } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <PageSpinner />
  if (status !== 'authenticated' || !profile) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (profile.must_change_password) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return <AppLayout />
}

const BotOpsPage = lazy(() => import('@/pages/BotOps'))
const HomePage = lazy(() => import('@/pages/Home'))
const AdaptersPage = lazy(() => import('@/pages/Adapters'))
const ConfigPage = lazy(() => import('@/pages/Config'))
const LogsPage = lazy(() => import('@/pages/Logs'))
const StatsPage = lazy(() => import('@/pages/Stats'))
const CachePage = lazy(() => import('@/pages/Cache'))
const ProvidersPage = lazy(() => import('@/pages/Providers'))
const PersonasPage = lazy(() => import('@/pages/Personas'))
const ChatSettingsPage = lazy(() => import('@/pages/ChatSettings'))
const ChatReplyPage = lazy(() => import('@/pages/ChatReply'))
const ModelUsagePage = lazy(() => import('@/pages/ModelUsage'))
const LearningPage = lazy(() => import('@/pages/Learning'))
const AmemorixPage = lazy(() => import('@/pages/Amemorix'))
const LocalChatPage = lazy(() => import('@/pages/LocalChat'))
const MembershipPage = lazy(() => import('@/pages/Membership'))
const DatabasePage = lazy(() => import('@/pages/Database'))

const PAGE_COMPONENTS: Partial<Record<string, LazyExoticComponent<ComponentType>>> = {
  home: HomePage,
  botops: BotOpsPage,
  adapters: AdaptersPage,
  config: ConfigPage,
  logs: LogsPage,
  stats: StatsPage,
  cache: CachePage,
  providers: ProvidersPage,
  personas: PersonasPage,
  'chat-settings': ChatSettingsPage,
  'chat-reply': ChatReplyPage,
  'model-usage': ModelUsagePage,
  learning: LearningPage,
  amemorix: AmemorixPage,
  'local-chat': LocalChatPage,
  membership: MembershipPage,
  database: DatabasePage,
}

const PAGE_ROUTES = CONSOLE_ROUTES.filter((route) => route.id !== 'login')

function PageForRoute({ routeId }: { routeId: string }) {
  const Component = PAGE_COMPONENTS[routeId]
  if (!Component) return <Navigate to="/home" replace />
  return <Component />
}

const router = createHashRouter(createRoutesFromElements(
  <>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<RequireAuth />}>
          {PAGE_ROUTES.map((route) => (
            <Route
              key={route.id}
              path={route.path}
              element={<PageForRoute routeId={route.id} />}
            />
          ))}
          <Route path="/dashboard" element={<Navigate to="/stats" replace />} />
          <Route path="/" element={<Navigate to="/home" replace />} />
          <Route path="*" element={<Navigate to="/home" replace />} />
        </Route>
  </>,
))

export default function App() {
  return <RouterProvider router={router} />
}
