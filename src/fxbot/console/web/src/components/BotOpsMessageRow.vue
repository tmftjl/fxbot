<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { Top } from '@element-plus/icons-vue'
import type { BotOpsBot, BotOpsMedia, BotOpsMessage } from '@/api/botops'
import { cachedImageSize, rememberImageSize, validImageSize, type ImageSize } from '@/composables/botOpsImageSizes'
import { useAvatarVersion } from '@/composables/avatarVersion'

const props = defineProps<{
  message: BotOpsMessage
  bot?: BotOpsBot
  group: boolean
  quoted?: BotOpsMessage
  highlight: boolean
}>()
const emit = defineEmits<{
  recall: [message: BotOpsMessage]
  quote: [message: BotOpsMessage]
  mention: [message: BotOpsMessage]
  jump: [message: BotOpsMessage]
  record: [message: BotOpsMessage]
  beforeLayout: []
  afterLayout: []
}>()
const failed = ref(new Set<number>())
const original = ref(new Set<number>())
const measured = ref<Record<string, ImageSize>>({})
const avatarVersion = useAvatarVersion()
const avatar = computed(() => {
  if (props.message.direction === 'out') return props.bot?.avatar || ''
  const id = props.message.user_id
  const version = avatarVersion.value
  if (props.bot?.platform === 'qq') {
    return `https://q.qlogo.cn/qqapp/${props.bot.bot_id}/${id}/100?v=${version}`
  }
  return props.bot?.platform.startsWith('onebot')
    ? `https://q1.qlogo.cn/g?b=qq&nk=${id}&s=100&v=${version}`
    : ''
})
const time = computed(() => new Date(props.message.created_at * 1000).toLocaleString('zh-CN', {
  month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
}))
const initial = computed(() => ((props.message.user_name || props.message.user_id).trim().replace(/^[^\p{L}\p{N}]+/u, '') || '?').slice(0, 1))
const recordTitle = computed(() => props.message.chat_record ?
  ((props.message.text || '').split(/\r?\n/, 1)[0]?.trim() || '[聊天记录]') : '[合并转发]')
const recordCount = computed(() => (props.message.text.match(/^=== 消息 \d+ ===$/gm) || []).length)
const quoteName = computed(() => {
  const quoted = props.quoted
  if (quoted?.direction === 'out') return props.bot?.name || quoted.user_name || '机器人'
  const replyName = props.message.reply?.user_name
  if (replyName === '控制台' || replyName === 'Bot') return props.bot?.name || replyName
  return quoted?.user_name || replyName || '原消息'
})
const labels = { image: '图片', video: '视频', voice: '语音', file: '文件' }
const quotePreview = computed(() => {
  const text = props.message.reply?.text?.trim()
  if (text) return text
  const source = props.quoted
  if (!source) return '引用了一条消息'
  if (source.chat_record || source.text?.startsWith('[群聊的聊天记录]')) return '[群聊的聊天记录]'
  if (source.text) return source.text.replace(/\s+/g, ' ').slice(0, 60)
  if (source.forward) return '[合并转发]'
  const first = source.media?.[0]
  if (!first) return '引用了一条消息'
  return first.type === 'file' ? `[文件] ${first.name || ''}`.trim() : `[${labels[first.type] || '媒体'}]`
})

async function imageError(index: number) {
  emit('beforeLayout')
  if (props.message.media[index]?.thumb && !original.value.has(index)) original.value = new Set([...original.value, index])
  else failed.value = new Set([...failed.value, index])
  await nextTick()
  emit('afterLayout')
}
function openImage(src: string) { window.open(src, '_blank', 'noopener') }

function sizeText(size?: number) {
  if (!size || size < 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${(size / 1024 / 1024 / 1024).toFixed(1)} GB`
}

function sizeOf(item: BotOpsMedia) {
  return validImageSize(item.width, item.height) || measured.value[item.src] || cachedImageSize(item.src)
}

function imageStyle(item: BotOpsMedia) {
  const size = sizeOf(item)
  if (!size) return { width: 'min(180px, 48vw)', aspectRatio: '1' }
  const scale = Math.min(1, 320 / size.width, 400 / size.height)
  return { width: `min(${Math.round(size.width * scale)}px, 48vw)`, aspectRatio: `${size.width} / ${size.height}` }
}

async function imageLoaded(item: BotOpsMedia, event: Event) {
  const image = event.target as HTMLImageElement
  const size = validImageSize(image.naturalWidth, image.naturalHeight)
  if (!size) return
  if (sizeOf(item)) return
  emit('beforeLayout')
  rememberImageSize(item.src, size)
  measured.value = { ...measured.value, [item.src]: size }
  await nextTick()
  emit('afterLayout')
}
</script>

<template>
  <div class="chat-row" :class="[message.direction, { recalled: message.recalled, highlight }]" :data-message-id="message.id">
    <el-avatar :size="38" :src="avatar" class="chat-avatar">{{ initial }}</el-avatar>
    <div class="chat-main">
      <div class="bubble-meta">
        <span v-if="message.direction === 'in'" class="sender">{{ message.user_name || message.user_id }}</span>
        <span>{{ time }}</span>
        <el-tag v-if="message.recalled" size="small" type="info">已撤回</el-tag>
        <el-button v-else-if="message.can_recall" link type="primary" size="small" @click="emit('recall', message)">撤回</el-button>
        <el-button v-if="!message.recalled" link type="primary" size="small" @click="emit('quote', message)">引用</el-button>
        <el-button v-if="group && message.direction === 'in' && !message.recalled" link type="primary" size="small" @click="emit('mention', message)">@</el-button>
      </div>
      <div v-if="message.reply" class="quote-block" @click="emit('jump', message)">
        <span class="quote-name">{{ quoteName }}</span>
        <span class="quote-text">{{ quotePreview }}</span>
        <el-icon><Top /></el-icon>
      </div>
      <div v-if="message.chat_record || message.forward" class="bubble record" @click="emit('record', message)">
        <strong>{{ recordTitle }}</strong>
        <div>{{ message.chat_record ? `${recordCount} 条消息 · ` : '' }}点击查看聊天记录</div>
      </div>
      <div v-else-if="message.text" class="bubble">{{ message.text }}</div>
      <template v-for="(item, index) in message.media" :key="`${item.type}-${index}-${item.src}`">
        <div v-if="item.type === 'image' && item.src && !failed.has(index)" class="image-slot" :style="imageStyle(item)">
          <img :src="original.has(index) ? item.src : (item.thumb || item.src)" loading="lazy" decoding="async"
            alt="图片消息" @load="imageLoaded(item, $event)" @error="imageError(index)" @click="openImage(item.src)" />
        </div>
        <video v-else-if="item.type === 'video' && item.src" :src="item.src" controls preload="none" />
        <audio v-else-if="item.type === 'voice' && item.src" :src="item.src" controls preload="none" />
        <a v-else-if="item.type === 'file'" :href="item.src || undefined" :download="item.name || undefined"
          class="bubble file-card" :class="{ disabled: !item.src }" @click="!item.src && $event.preventDefault()">
          <span class="file-name">{{ item.name || '文件' }}</span>
          <span class="file-size">{{ item.src ? sizeText(item.size) || '点击下载' : '暂不可用' }}</span>
        </a>
        <div v-else class="bubble expired">[{{ labels[item.type] }}已过期或暂不可用]</div>
      </template>
      <div v-if="message.media_expired" class="bubble expired">[媒体已过期]</div>
      <div v-else-if="!message.text && !message.media.length && !message.forward && !message.reply" class="bubble">{{ message.images ? '[图片]' : '[消息]' }}</div>
    </div>
  </div>
</template>

<style scoped>
.chat-row { display: flex; gap: 10px; padding: 8px 10px; align-items: flex-start; }
.chat-row.out { flex-direction: row-reverse; }
.chat-row.recalled { opacity: .55; }
.chat-row.highlight { background: var(--color-primary-soft); border-radius: 8px; }
.chat-avatar { flex: none; background: var(--color-bg-secondary); }
.chat-main { display: flex; flex-direction: column; align-items: flex-start; max-width: 76%; min-width: 0; }
.out .chat-main { align-items: flex-end; }
.bubble-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-bottom: 4px; color: var(--color-text-tertiary); font-size: 11px; }
.bubble-meta :deep(.el-button) { height: 18px; margin: 0; padding: 0 2px; }
.sender { color: var(--color-text-secondary); }
.bubble { max-width: 100%; padding: 8px 12px; border: 1px solid var(--color-border-light); border-radius: 10px; background: var(--color-bg-tertiary); font-size: 13px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.out .bubble { background: var(--color-primary); color: white; }
.record { cursor: pointer; min-width: 170px; }
.record div { font-size: 11px; opacity: .8; }
.quote-block { display: flex; align-items: center; gap: 8px; max-width: 100%; padding: 8px 10px; margin-bottom: 6px; border-left: 3px solid var(--color-primary); background: var(--color-bg-secondary); border-radius: 6px; font-size: 12px; cursor: pointer; }
.quote-name { flex: none; font-weight: 600; }
.quote-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.image-slot { flex: none; margin-top: 6px; border-radius: 8px; overflow: hidden; background: var(--color-bg-secondary); }
.image-slot img { display: block; width: 100%; height: 100%; object-fit: contain; object-position: left top; cursor: zoom-in; }
.out .image-slot img { object-position: right top; }
video { width: min(280px, 48vw); height: 210px; margin-top: 6px; border-radius: 8px; background: black; }
audio { width: min(260px, 48vw); height: 54px; margin-top: 6px; }
.file-card { display: flex; flex-direction: column; gap: 2px; min-width: 120px; max-width: 100%; margin-top: 6px; text-decoration: none; color: inherit; }
.file-card.disabled { opacity: .6; cursor: default; }
.file-name { overflow-wrap: anywhere; }
.file-size { color: var(--color-text-tertiary); font-size: 11px; }
.out .file-card .file-size { color: rgba(255, 255, 255, .75); }
.expired { color: var(--color-text-tertiary); font-size: 12px; }
</style>
