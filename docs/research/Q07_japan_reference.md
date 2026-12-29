# Q07 Japan reference scenario: do not confuse it with APAC-wide requirements

English | [日本語](./Q07_japan_reference.ja.md)

**Question:** which facts about Japan's payment systems and rules can inform this design, and which must not be treated as requirements for the whole Asia-Pacific region?

**Conclusion:** Japan is a reference scenario. No decision fixes it as the country of actual deployment. Use this note as a list of points to verify when adopting the design in a country. It does not conclude that anything complies with the law.

**Status:** as of 2026-11-02. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

The primary sources below can be traced from earlier research and teaching materials. Their complete texts and latest revisions were not retrieved again this time.

- [Zengin-Net: next-system announcement](https://www.zengin-net.jp/announcement/pdf/announcement_241017-01.pdf)
- [Zengin-Net: expert-panel materials](https://www.zengin-net.jp/zengin_net/pdf/250110_paper2.pdf)
- [Zengin-Net: new payment-system materials](https://www.zengin-net.jp/announcement/pdf/announcement_20260319-3.pdf)
- [FSA: supervisory guidelines for small/regional financial institutions](https://www.fsa.go.jp/common/law/guide/chusho/02c.html)
- [FSA: operational resilience](https://www.fsa.go.jp/news/r4/ginkou/20230427/02.pdf)
- [FSA: AI discussion paper](https://www.fsa.go.jp/news/r7/sonota/20260303/aidp.html)

The earlier notes R02, R04 and N11 have been lost. Their source IDs alone do not confirm any new regulation or timeline.

## Important distinctions

Each row separates things that are easily merged.

| Issue | Treatment |
| --- | --- |
| Eighth-generation Zengin system, API gateway, ISO 20022 | These are different change programs. Do not merge them into one deadline or one obligation to migrate |
| Retirement of the relay computers (RC) | The sources disagree. The textbook says “2035 / proposal to advance to 2032”, and the old research says “2032 confirmed.” Do not base a decision on either until the operator's latest material settles it |
| New payment system | Keep its study, the decision to build it and its target go-live separate from the confirmed specifications of existing rails |
| Domestic processing | The scenario itself makes this mandatory. Do not claim that Japanese law requires it uniformly for all banking data |
| FISC, supervisory guidelines, PFMI | They differ in which organizations they cover, their legal status and who requires them. International reference standards are not direct duties of an individual bank |
| Economic security | It depends on the designated operators, the specified critical equipment and the scope of outsourcing. The number of products does not determine whether notification is required |

## Country-adoption records

When adopting the design in a country, record the following in one table:

- **Rail:** the target rail, its operator, message versions and usage guidelines (UG), and the point after which a payment cannot be reversed.
- **Oversight:** authorities and auditors.
- **Data:** classification, retention and recovery.
- **Operation:** the operating organization, keys and support access.
- **Deployment:** where services, models and evaluation run.
- **Standards:** signing and anonymization.
- **Upkeep:** the responsible people at each bank and at the alliance, when the compliance check expires and what triggers a recheck.

Do not assume that Japan's domestic region pairs exist in other countries or apply to every service.

The old estimate used 30 banks, 4 waves and a rate per person-month. These were not requirements from actual banks. Use them only as historical assumptions in [Q08](./Q08_pricing_cost_inputs.md). The current [PRD](../prd.md) uses two fictional banks and synthetic data.

## What is still unknown

- The confirmed retirement date of the relay computers.
- The current text of the laws, guidelines and timelines listed above.
- How the rules on economic security, privacy and retention periods apply. Confirm this with legal counsel and the authoritative texts.
