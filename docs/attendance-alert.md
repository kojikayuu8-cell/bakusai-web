# あやめ出勤アラート（お気に入りのみ）

あやめの当日出勤を定期取得し、**通知リストのお気に入り**に変化があったときだけアラートします。

## 通知条件

- 監視対象ファイル: `data/watch_favorites.json`（サイト用コピー: `docs/data/watch_favorites.json`）
- `shops.ayame` に載った名前の追加・削除・時間/ステータス変更だけ Slack / Issue に送る
- リストが空のときは通知しない（サイト更新自体は続ける）
- 疎通確認は Actions の `force_notify=yes`

## お気に入りを通知リストに載せる

1. サイトで ★ お気に入り登録
2. [お気に入りページ](https://kojikayuu8-cell.github.io/bakusai-web/?shop=ayame#fav) を開く
3. 「通知リストを書き出す」または「名前をコピー」
4. このチャットに JSON / 名前を貼って「これで通知して」と送る  
   （または `data/watch_favorites.json` と `docs/data/watch_favorites.json` を同じ内容で更新して push）

## いま有効な通知先

- **この Cursor チャット**（30分ごとの裏監視。お気に入り差分があればここに要約）
- Slack Incoming Webhook（`ATTENDANCE_WEBHOOK_URL`）
- GitHub Issue: https://github.com/kojikayuu8-cell/bakusai-web/issues/5

## Slack（iPhone）

1. Secret `ATTENDANCE_WEBHOOK_URL` が入っていること
2. Actions → **ayame-attendance-watch** → Run workflow → `force_notify=yes` で疎通
3. iPhone Slack のチャンネル通知が一時停止になっていないこと

## 手動

```bash
python3 watch_ayame_attendance.py --apply --notify
```
