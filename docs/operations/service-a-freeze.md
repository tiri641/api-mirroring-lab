# Service A初回固定と保護確認

この手順は設計・準備であり、GitHub設定変更やmainへの書込みを許可するものではない。実行にはユーザーの明示承認と必要な管理者権限が必要。実際の個人情報や秘密値を証跡に含めない。

1. Service Aの直接CRUD、API契約、テスト結果を確認し、cleanな候補commit SHA、manifest、検証器の内容、契約digest、許可origin、設定例外を独立レビューする。未実施・失敗・不明の検証は成功扱いにしない。
2. 初回PRではprotected mainのtemplateだけをtrusted policyとし、candidate checkerがmanifest内のsource/contract digestとfreezeCommit treeを照合する。PRの承認者はchecker、workflow、manifest、Service A source、API契約の完全差分を確認する。
3. 現行main rulesetの他者承認、latest push approval、必須CI、Actions source固定、bypassなしを確認する。これらが効いていなければbootstrapを通さず停止する。
4. merge後、mainからmanifest、checker、freezeCommit SHAを再取得し、candidate digestと一致することを確認する。以降はbase manifestとbase checkerのみを使用する。baseのfrozen manifest/validatorが欠けた場合はfail closed。
5. 将来、独立GitHub App checkを導入できる場合は候補PRが変更できないcheckへ移行し、同名Actions successで代替できないことを実GitHubで検証する。bypass、直接push、未承認変更は拒否し、結果を記録する。
6. rulesetが無効、review bypassが追加、またはmanifest/checkerの照合が失敗した場合はService A固定未成立としてPhase 2移行を止める。
