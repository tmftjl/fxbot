export interface ImageSize { width: number; height: number }

// 只保留少量尺寸数字；认证令牌刷新不应造成相同图片重复缓存。
const sizes = new Map<string, ImageSize>()
function key(source: string) {
  const url = new URL(source, window.location.origin)
  url.searchParams.delete('token')
  url.searchParams.delete('thumb')
  return url.href
}

export function validImageSize(width?: number, height?: number): ImageSize | undefined {
  return width && height && Number.isFinite(width) && Number.isFinite(height)
    && width > 0 && height > 0 && width <= 100000 && height <= 100000 ? { width, height } : undefined
}

export function cachedImageSize(source: string) { return sizes.get(key(source)) }
export function rememberImageSize(source: string, size: ImageSize) {
  const id = key(source)
  sizes.delete(id)
  sizes.set(id, size)
  while (sizes.size > 2000) sizes.delete(sizes.keys().next().value!)
}
export function clearImageSizes() { sizes.clear() }
