import { api } from './client'

export interface BotItem { id: string; name: string }
export interface DailyCommandData { command: string; count: number }
export interface KeyMetrics {
  dau: number; dag: number; mau: number; mag: number
  retention: string; newUsers: number; churnedUsers: number; dauMauRatio: string; dagMagRatio: string
}
export interface CommandData { date: string; sentCommands: number; receivedCommands: number; commandCalls: number; imageGenerated: number }
export interface UserGroupData { date: string; users: number; groups: number }
const path = '/stats/dashboard'

export const dashboardApi = {
  getMetrics: (bot_id: string) => api.get<KeyMetrics>(`${path}/metrics`, { query: { bot_id } }),
  getCommands: (bot_id: string) => api.get<CommandData[]>(`${path}/commands`, { query: { bot_id } }),
  getUsersGroups: (bot_id: string) => api.get<UserGroupData[]>(`${path}/users-groups`, { query: { bot_id } }),
  getDailyCommands: (date: string, bot_id: string, end_date?: string) => api.get<DailyCommandData[]>(`${path}/daily/commands`, { query: { date, bot_id, end_date } }),
  getDailyGroupTriggers: (date: string, bot_id: string, end_date?: string) => api.get<Record<string, unknown>[]>(`${path}/daily/group-triggers`, { query: { date, bot_id, end_date } }),
  getDailyPersonalTriggers: (date: string, bot_id: string, end_date?: string) => api.get<Record<string, unknown>[]>(`${path}/daily/personal-triggers`, { query: { date, bot_id, end_date } }),
  getDailyCommandCounts: (days: number, bot_id: string) => api.get<Array<{ date: string; count: number }>>(`${path}/daily/command-counts`, { query: { days, bot_id } }),
  getBots: () => api.get<BotItem[]>(`${path}/bots`),
}
