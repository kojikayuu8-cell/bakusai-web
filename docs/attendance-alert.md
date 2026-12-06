# あやめ出勤アラート（裏監視）

あやめの当日出勤を定期取得し、前回と違うときアラートします。

## いま有効な通知先

- **この Cursor チャット**（30分ごとの裏監視。差分があればここに要約を投稿）
- GitHub Issue 枠: https://github.com/kojikayuu8-cell/bakusai-web/issues/5  
  （Actions 有効後はここにもコメントされます）

## Slack（iPhone）に飛ばす

監視自体は Actions 済み。あとは Webhook を Secret に入れるだけです。

1. Slack で Incoming Webhook を作る  
   https://api.slack.com/messaging/webhooks  
   （通知したいチャンネル向け。例: `#あやめ出勤`）
2. 出た URL（`https://hooks.slack.com/services/...`）をコピー
3. GitHub → `bakusai-web` → Settings → Secrets and variables → Actions  
   → New repository secret  
   - Name: `ATTENDANCE_WEBHOOK_URL`  
   - Value: その URL
4. Actions → **ayame-attendance-watch** → Run workflow  
   → `force_notify` を true にして実行（疎通テスト）
5. iPhone の Slack でそのチャンネルの通知が ON か確認  
   （チャンネルを開く → 名前 → Notifications → Mentions 以外も受け取る設定）

URL をチャットに貼らないでください。Secret にだけ入れてください。

## GitHub Actions ワークフロー

ワークフローは `.github/workflows/ayame-attendance-watch.yml`（コピー元: `ops/ayame-attendance-watch.yml`）。
30 分ごとの schedule と手動 Run workflow があります。

## 手動

```bash
python3 watch_ayame_attendance.py --apply --notify
```
