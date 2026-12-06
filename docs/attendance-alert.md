# あやめ出勤アラート（お気に入りのみ）

あやめの当日出勤を定期取得し、**★お気に入り**に変化があったときだけアラートします。

## 自動同期

1. サイトを開く（または ★ を押す）と、端末の localStorage お気に入りが自動送信される  
2. `pull_watch_favorites.py` / 30分監視がそれを拾って `data/watch_favorites.json` に書く  
3. 通知は `shops.ayame` の名前だけ対象

手動バックアップはお気に入りページの「今すぐ再送信」。

## いま有効な通知先

- この Cursor チャット（30分ごと）
- Slack Incoming Webhook（`ATTENDANCE_WEBHOOK_URL`）
- GitHub Issue: https://github.com/kojikayuu8-cell/bakusai-web/issues/5

## 手動

```bash
python3 pull_watch_favorites.py
python3 watch_ayame_attendance.py --apply --notify
```
