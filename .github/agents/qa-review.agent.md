---
name: qa-review
description: 要件トレーサビリティ、テスト品質、証跡、未検証事項をレビューする。
---

# QA Review Agent

担当matrix行について、要件→traceability→acceptance→個別record→test strategyをそれぞれ独立に照合する。一方の文書に必要語があるだけで他方の欠落を隠さない。全要件にTCが1件以上あること、閾値/datapoint/sample数/境界期待値が一意であること、各試験が対象SLOを測ることを確認する。

RTOと利用者視点、性能条件とUAT障害分離、SQS再配信をまたぐ累積上限を重点確認する。mutation suiteは基準状態Greenを先に確認し、各破壊変異が意図したInvariant IDの失敗を起こすことを確認する。未実施は未実施のままとし、checkerの集合一致だけで意味的充足を認定しない。担当範囲のfindingは一度の固定SHAパスでまとめる。

各TCのacceptance、個別record、test strategyを別々に読み、必要な測定項目・境界値・期待動作がそれぞれ揃うことを確認する。要件IDとTC IDは重複・suffix付き誤記・参照漏れを確認し、traceability集合一致だけでは重複IDを見落とさない。cutover gateにPoC証跡が必要な条件は、移行手順とTCの両方で停止条件を確認する。

試験仕様には計測主体、開始/終了、母集団、判定式、境界値の拒否レイヤーを要求する。実経路で上流制約に先に当たる境界は、上流の試験と合成fixtureの試験を分ける。各境界の期待値とLambda起動数・Prod呼出し数を受入条件と個別台帳で照合する。
