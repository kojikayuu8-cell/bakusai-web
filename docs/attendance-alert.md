# あやめ出勤アラート（裏監視）

あやめの当日出勤を定期取得し、前回と違うときアラートします。

## いま有効な通知先

- **この Cursor チャット**（30分ごとの裏監視。差分があればここに要約を投稿）
- GitHub Issue 枠: https://github.com/kojikayuu8-cell/bakusai-web/issues/5  
  （Actions 有効後はここにもコメントされます）

## GitHub Actions を有効にする（推奨・恒久）

この環境のトークンに `workflow` 権限がないため、YAML は `ops/ayame-attendance-watch.yml` に置いてあります。

1. そのファイルを `.github/workflows/ayame-attendance-watch.yml` にコピーして push  
   （または PAT に workflow 権限を付けて同じ配置で push）
2. 任意: Discord / Slack の Incoming Webhook URL を  
   repo Secrets の `ATTENDANCE_WEBHOOK_URL` に保存
3. Actions タブで **ayame-attendance-watch** が 30 分ごとに走ることを確認

## 手動

```bash
python3 watch_ayame_attendance.py --apply --notify
```
