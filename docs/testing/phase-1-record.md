# Phase 1 検証記録

## TDD

実装担当からの報告では、Service Aのclient module未存在、production HTTP許可、timeout後の再試行に対するテストをRedからGreenへ変更した。Service BではvalidationとHTTP module未存在、およびProdのX-Mirror-Lease拒否に対するRedからGreenを確認した。Redの元出力と実行時コミットは保存されておらず、再現可能な完全証跡としては未取得である。

## 検証状況

Service Bの隔離PostgreSQLで `npm run test:integration:coverage` を実行し、単体・結合の7テストが成功した。読込済みのhttp.tsとvalidation.tsの行96.18%、分岐92.42%、関数90.91%で、server.tsは対象外である。

OpenAPI paginationの実HTTP契約に対し、limit上限・after UUID・ページresponse境界のchecker mutationを追加した。実装前はlimit mutationが検出されずテストが失敗、query schema照合実装後はlimit/cursor/responseの全mutationを拒否し契約テスト成功。ページング統合テストは101件のUnicode合成ユーザーで1 MiB response cap、cursor順、無効query、文字数上限を検証し成功した。

Playwrightの直接CRUDはローカルNodeとPostgreSQLで成功した。その後、Service AのDebianベースのDockerfileを一時利用し、隔離ComposeとPlaywrightで再検証して1件成功した。追跡するDockerfileへ同じ変更を反映し、Service Aをコミット `ced2b626f2b210973a3e5fe1022e73a8ae989330` で固定した。

## ローカル性能の暫定測定

k6 1.3.0をホストネットワークで実行し、ローカルNode.jsのService BからPostgreSQLへの空一覧GETを1 VUで測定した。warm-upと計測はそれぞれ2分。run ID `f628584a-ced2-4b88-95c3-2c572a35c349`、UTC開始 `2026-11-29T04:42:52Z`、終了 `2026-11-29T04:46:46Z`。計測区間の成功は153,647件、失敗0件、p50 0.665 ms、p95 0.928 ms、p99 1.26 msだった。ただし最小値が負になる時計異常を検出したため正式な性能判定には使えない。時計と測定環境を調査して再測定する。AWSでの比較判定には使用しない。

正式な性能ベースライン証跡、最新候補SHAに対する独立レビュー完了、最新CI必須check完了は未確認。AWS実機検証は対象外。
