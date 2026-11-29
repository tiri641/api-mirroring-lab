# ADR-006 CodeDeployなしのデプロイ

## 決定案

GitHub Actions OIDC + CDK + ECR + ECS標準ローリング更新 + Lambda Version/Alias weighted routingを使う。CodeDeployは使わない。

## カナリア案

1. 新Lambda Version発行。
2. Aliasを旧90%/新10%に更新。
3. 5分間、Error/Duration/Throttle/本番影響を監視。
4. 合格なら新100%、不合格なら旧100%へAliasを戻す。

低トラフィックではweighted aliasの実測比率に分散がある。GitHub Actions停止時はCloudFormation/CDKの完了状態、Alias version、ECS deployment healthをAWS CLI read-onlyで確認し、未完了を再実行せず、Runbookに沿って手動復旧する。

\n
