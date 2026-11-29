# aidd-targets

AIDD の検品(`anjo-da-maquina/aidd-inspection`(検品所))を試すための**テスト対象システム群**。いずれも標準ライブラリのみの小さな Web アプリで、要望(requirements.yaml)・設計書(design.yaml)・実機(app/)を持つ。`BUG` 環境変数で不具合を意図的に混入できる(検査が見抜けるかの確認用)。

| 名前 | 主な観点 |
|---|---|
| orders | 入力規則・必須・最大長・遷移・項目ラベル |
| loan | ラジオ/プルダウン/コンボ/チェック、表示・活性切替、禁止文字、形式 |
| inventory | テーブル初期表示・ソート、DB 初期値・更新、ボタン一式、タブ順 |
| wizard | 多段画面、戻る復元、キー制御、フォーカス、期間の論理 |
| meeting_room | AI が要望だけから生成した実運用1回目(未修正の素の成果物。結果は aidd の docs/RUN_LOG.md) |

使い方: `python -m aiddgate gate2 samples/orders --app samples/orders/app/server.py`(aidd-inspection 側のコマンド)。
wizard の R-304 は曖昧要求で、人間の resolution を待っている(捏造しない)。
