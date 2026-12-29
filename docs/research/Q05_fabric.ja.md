# Q05 Fabric：必要性を測定して追加する監視・分析候補

[English](./Q05_fabric.md) | 日本語

**問い：** MVPの監視と分析に、Microsoft Fabricは必要か。

**結論：** 最初は要らない。MVPは、軽量なUIと、固定した規則による決定論の監視で始める。必要性を測定で示せたら、Fabricを加えられる。以前の調査は、Fabric F64を全案に共通の必須費用としていた。この前提は外した。

**状態：** 2026-11-02時点。共通の状態と限界：[ドキュメント索引](../README.ja.md#表記と限界)。

## 出典と確認範囲

2026-11-02に読んだのは、Q05-S002とQ05-S004である。ほかは、採用の前に確認する参照先である。

| ID | 一次資料 | 状態・確認した論点 |
| --- | --- | --- |
| Q05-S001 | [リージョン別提供](https://learn.microsoft.com/en-us/fabric/admin/region-availability) | 旧調査参照。個別の機能、容量、復旧先は導入の前に確認する |
| Q05-S002 | [Copilotのプライバシー](https://learn.microsoft.com/en-us/fabric/fundamentals/copilot-privacy-security) | 2026-11-02。米国とEUの外では、Copilotは既定で無効である。使うには、域外での処理を許可する設定が必要になる |
| Q05-S003 | [Copilotのテナント設定](https://learn.microsoft.com/en-us/fabric/admin/service-admin-portal-copilot) | 設定の参照先。採用するテナントで有効な値は未確認 |
| Q05-S004 | [Activator](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/data-activator/activator-introduction) | 2026-11-02。イベントが条件を満たすとアクションを起動する。ステートレスなストリーミング規則は低遅延と書かれているが、これは本件全体のサービス水準目標（SLO）ではない |
| Q05-S005 | [送信アクセス保護](https://learn.microsoft.com/en-us/fabric/security/workspace-outbound-access-protection-overview) | 旧調査参照。共有やPrivate Linkなどとの組み合わせは未検証 |
| Q05-S009 | [DR](https://learn.microsoft.com/en-us/fabric/security/disaster-recovery-guide) | 旧調査参照。データの種別、リージョンの組、復元後の制約を採用の前に確認する |

## 条件付き採用

**監視の判定は、承認済みの規則で行う。** LLMには依存させない。

**2つ目の監視は、価値を示してから加える。** 両方の監視に同じ固定リプレイを流し、適合率、再現率、検知時間、判定の不一致、運用工数を比べる。両方が同じ入力を失う場合、同じ誤った規則を使う場合、同じ権限の基盤やリージョンが止まる場合は、二重にしただけでは防げない。

**Activatorを本番決済の操作につながない。** 異常を人に知らせ、人の判断につなぐために使う。

**Fabricの容量を国内に置くだけでは足りない。** Copilotや接続先のサービスも国内で処理することは示せない。

**F64を既定にしない。** 必要かどうかは、閲覧者の数、ライセンス、処理量で決まる。より小さい容量や既存のUIと比べてから決める。

## 共有パターン

データを銀行の外へ出す順序は決まっている。

1. 元の記録を行内に保持する。
2. 許可したスキーマと粒度だけに絞る。少数の集団は値を伏せ、差分から個別の情報を推測できる照会を制限する。
3. 匿名化を確認できたテスト指標だけを共有する。

共有の方式を変えても、この境界は変わらない。コピーしない外部共有でも、他のテナントが閲覧や処理をできれば情報の共有である。送信アクセス保護を弱めた共有専用の領域は、それだけでは安全ではない。入力、出力、権限、送信先を検証する。

## まだ分かっていないこと

- 実際の地域と、ネットワーク設定の組み合わせ。
- 複製先と復旧先。
- 業務条件を含む規則の遅延。
- 費用に見合う効果があるか。

US-24の証拠がそろうまで、FabricをMVPの必須にしない。US-24は、監視の二重化で見逃しが減るかを確かめる、PRDのユーザーストーリーである。

関連：[ADR-E05](../adr/ADR-E05_deterministic-cutover-monitoring.ja.md)、[検証計画](../validation.ja.md)。
