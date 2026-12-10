import { ref } from 'vue'

const avatarVersion = ref(Date.now())

/** 头像 URL 的版本号；页面加载或手动刷新时变化，绕过 QQ CDN 的 30 天缓存。 */
export function useAvatarVersion() {
  return avatarVersion
}

export function bumpAvatarVersion() {
  avatarVersion.value = Date.now()
}
