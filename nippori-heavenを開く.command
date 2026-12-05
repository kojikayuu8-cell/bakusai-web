#!/bin/bash
# macOS: ダブルクリックでローカル nippori-heaven を開く
cd "$(dirname "$0")"
./scripts/open.sh
echo
read -r -p "サーバは裏で動いています。閉じるには Enter: " _
