import { useState } from 'react'
import { CheckCircle2, CircleDashed, KeyRound, RefreshCw, Server } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import type { ConnectionState, SettingsState } from '@/lib/types'

type Props = {
  settings: SettingsState
  connection: ConnectionState
  onSave: (serverUrl: string, key: string) => Promise<void>
  onCheck: () => Promise<void>
}

export function SettingsPage({ settings, connection, onSave, onCheck }: Props) {
  const [serverUrl, setServerUrl] = useState(settings.serverUrl)
  const [clientKey, setClientKey] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    setBusy(true)
    try {
      await onSave(serverUrl, clientKey)
      setClientKey('')
    } catch {
      return
    } finally {
      setBusy(false)
    }
  }

  const statusColor =
    connection.state === 'connected'
      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
      : connection.state === 'error' || connection.state === 'unavailable'
        ? 'border-red-500/30 bg-red-500/10 text-red-300'
        : 'border-border bg-muted text-muted-foreground'

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold">Kết nối và cài đặt</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Cấu hình server xử lý tác vụ cho ứng dụng desktop này.
        </p>
      </div>

      <Card className="p-5">
        <div className="flex items-start gap-3">
          <div className="rounded-md bg-primary/15 p-2 text-primary">
            <Server size={18} />
          </div>
          <div>
            <h2 className="text-sm font-semibold">Server</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              URL server và key client được lưu trên thiết bị này.
            </p>
          </div>
        </div>

        <div className="mt-5 space-y-4">
          <label className="block">
            <span className="field-label">Địa chỉ server</span>
            <Input
              value={serverUrl}
              onChange={(event) => setServerUrl(event.target.value)}
              placeholder="http://127.0.0.1:8787"
              autoComplete="url"
            />
          </label>
          <label className="block">
            <span className="field-label">Key client</span>
            <Input
              type="password"
              value={clientKey}
              onChange={(event) => setClientKey(event.target.value)}
              placeholder={settings.clientKeyConfigured ? 'Đã lưu · nhập key mới để thay đổi' : 'Nhập key client'}
              autoComplete="new-password"
            />
            <span className="mt-1 block text-xs text-muted-foreground">
              Để trống để giữ key đã lưu. Không nhập key API của nhà cung cấp vào client.
            </span>
          </label>

          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={() => void submit()} disabled={busy}>
              <KeyRound size={15} />
              {busy ? 'Đang lưu…' : 'Lưu kết nối'}
            </Button>
            <Button variant="secondary" onClick={() => void onCheck()} disabled={busy}>
              <RefreshCw size={15} />
              Kiểm tra server
            </Button>
            <Badge className={statusColor}>
              {connection.state === 'connected' && <CheckCircle2 size={13} />}
              {connection.state === 'unknown' && <CircleDashed size={13} />}
              {connection.message}
            </Badge>
          </div>
        </div>
      </Card>

      <Card className="p-5">
        <h2 className="text-sm font-semibold">Lưu trữ trên thiết bị</h2>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">
          Project và file đầu ra được lưu trong thư mục tài liệu của người dùng. Cấu hình kết nối được lưu trong AppData.
        </p>
        <p className="mt-2 text-xs text-muted-foreground">
          Client gửi prompt và ảnh tham chiếu tới server khi tạo tác vụ. Trợ lý AI gửi chủ đề và kịch bản qua server tới Google Gemini.
        </p>
      </Card>

      <Card className="flex items-center justify-between p-5 opacity-75">
        <div>
          <h2 className="text-sm font-semibold">Tài khoản và gói dịch vụ</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Client hiện chưa có đăng nhập hoặc thông tin gói.
          </p>
        </div>
        <Badge className="border-border bg-muted text-muted-foreground">Sắp ra mắt</Badge>
      </Card>
    </div>
  )
}
