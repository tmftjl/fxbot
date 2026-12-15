export interface ConsoleSection {
  id: string
  label: string
}

export interface ConsoleRoute {
  id: string
  path: string
  label: string
  section: string
  owner: string
}

export const CONSOLE_SECTIONS: ConsoleSection[] = [
  { id: 'framework', label: '框架' },
  { id: 'overview', label: '概览' },
  { id: 'ops', label: '运维' },
  { id: 'stats', label: '统计' },
  { id: 'ai', label: 'AI' },
  { id: 'business', label: '业务' },
  { id: 'system', label: '系统' },
]

export const CONSOLE_ROUTES: ConsoleRoute[] = [
  { id: 'login', path: '/login', label: '登录', section: 'framework', owner: 'Shell' },
  { id: 'home', path: '/home', label: '主页', section: 'overview', owner: 'Shell' },
  { id: 'stats', path: '/stats', label: '数据看板', section: 'stats', owner: 'Stats-UI' },
  { id: 'botops', path: '/botops', label: 'Bot 操作台', section: 'ops', owner: 'BotOps' },
  { id: 'adapters', path: '/adapters', label: '适配器配置', section: 'ops', owner: 'Ops' },
  { id: 'config', path: '/config', label: '插件配置', section: 'ops', owner: 'Ops' },
  { id: 'logs', path: '/logs', label: '运行日志', section: 'ops', owner: 'Ops' },
  { id: 'cache', path: '/cache', label: '缓存', section: 'stats', owner: 'Stats-UI' },
  { id: 'providers', path: '/providers', label: '模型配置', section: 'ai', owner: 'AI-Config' },
  { id: 'personas', path: '/personas', label: '人格管理', section: 'ai', owner: 'AI-Config' },
  { id: 'chat-settings', path: '/chat-settings', label: '对话设置', section: 'ai', owner: 'AI-Config' },
  { id: 'chat-reply', path: '/chat-reply', label: '接话与运行', section: 'ai', owner: 'AI-Config' },
  { id: 'model-usage', path: '/model-usage', label: '模型用量', section: 'ai', owner: 'AI-Config' },
  { id: 'learning', path: '/learning', label: '学习', section: 'ai', owner: 'Memory-UI' },
  { id: 'amemorix', path: '/amemorix', label: '长期记忆', section: 'ai', owner: 'Memory-UI' },
  { id: 'local-chat', path: '/local-chat', label: '直接对话', section: 'ai', owner: 'Account-UI' },
  { id: 'membership', path: '/membership', label: '会员续费', section: 'business', owner: 'Account-UI' },
  { id: 'database', path: '/database', label: '数据库管理', section: 'system', owner: 'Database-UI' },
]
