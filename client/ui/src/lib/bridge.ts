import type { BridgeApi } from './types'

export function getBridge(): BridgeApi | null {
  return window.pywebview?.api ?? null
}

export async function callBridge<T>(
  method: (api: BridgeApi) => Promise<T>,
): Promise<T> {
  const api = getBridge()
  if (!api) {
    throw new Error('Thao tác này chỉ khả dụng trong ứng dụng desktop.')
  }
  return method(api)
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Đã xảy ra lỗi không xác định.'
}
