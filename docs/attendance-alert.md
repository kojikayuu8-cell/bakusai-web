# あやめ出勤アラート（裏監視）

30分ごとに風俗情報のあやめ当日出勤を取得し、前回と違うときアラートします。

## 届く場所

1. **GitHub Issue**「あやめ出勤アラート」へのコメント（リポジトリ監視でメール通知可）
2. **任意** Discord / Slack などの Incoming Webhook

## Webhook を足す（任意）

1. Discord または Slack で Incoming Webhook URL を発行
2. GitHub リポジトリ → Settings → Secrets and variables → Actions
3. Secret 名 `ATTENDANCE_WEBHOOK_URL` に URL を保存

未設定でも Issue コメントは出ます。

## 手動実行

Actions タブの **ayame-attendance-watch** → Run workflow  
疎通だけ確認するときは `force_notify` を true にしてください。

```bash
python3 watch_ayame_attendance.py --apply --notify
```
