import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const workflowLabels: Record<string, string> = {
  transition_video: 'Video chuyển cảnh',
  single_video: 'Video đơn',
  batch_video: 'Video song song',
  ai_video: 'Trợ lý AI',
  youtube_production: 'Sản xuất YouTube bằng AI',
  image: 'Tạo ảnh',
}

export const statusLabels: Record<string, string> = {
  idle: 'Chờ xử lý',
  queued: 'Đang chờ',
  running: 'Đang chạy',
  success: 'Hoàn thành',
  failed: 'Lỗi',
  needs_edit: 'Cần chỉnh sửa',
}

export function formatDate(value?: string) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.valueOf())
    ? '—'
    : new Intl.DateTimeFormat('vi-VN', {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(date)
}
