# Past payment-modernization and ISO 20022 cases

English | [日本語](./payment-rail-cases.ja.md)

This document is for people who plan a payment-system migration, or who want to check the reasoning behind this repository's design. It covers 15 public cases and six supplementary ones: what happened, why, and what each means for the scenario studied here. In that scenario, an alliance of Asian regional banks modernizes its payment rail with the help of AI agents.

Three findings matter most.

- Changing the message format and renewing a whole payment system are different jobs with different risks.
- Rich ISO 20022 data is lost when it is converted back to an older format, so a plan for the loss is needed.
- Governance can be a greater risk than technology. Supplier control, fallback plans that work, licences and agreement among key users each caused trouble in at least one case.

Few cases published measurable benefits. They say more about how migrations go right or wrong than about how much they save.

**Status (2026-11-02):** This is the canonical case research for the scenario. The original cases and sources are kept, and the conditions under which each lesson applies have been clarified. Not every original source was retrieved again. The current design is in the [PRD](../prd.md) and its evidence in the [validation plan](../validation.md). Shared status and limitations are in the [documentation index](../README.md#terminology-and-limitations).

## 1. How to read and limits

**Scope.** The research date is 2026-10-27, and every source was retrieved or checked by then. The 15 cases comprise seven from Asia, Japan and Australia and eight from Europe, the Americas or worldwide. They were chosen to inform decisions on architecture, technology and migration strategy. Publications by central banks, operators, regulators and banks took priority, and major numbers were cross-checked against the originals.

**Facts and analysis.** A fact carries a citation `[n]` that points to the [sources](#8-sources). **💡** marks the author's interpretation or inference, which the source does not state. Where public information does not settle a point, the text says "unconfirmed" and does not guess.

**Case numbers.** C1–C15 are the same cases throughout. D1–D5 are the [five detailed cases](#5-five-detailed-cases).

**How far the comparison holds.** 💡 Most of these cases are national or industry-wide systems, while the scenario concerns a gateway shared by regional banks. Zengin ([D1](#d1-zengin-shared-connection-upgrade-complete-outage-and-layered-renewal)) is the closest match. Some methods work only if the payment rail allows them ([6.2](#62-migrationgovernance)). No case proves that the scenario's targets can be met, and this document does not claim that this repository's product would have prevented any incident.

### Confidence in a source

| Confidence | Meaning | Example |
| --- | --- | --- |
| **A** | Published by the operator, a central bank, a regulator, a public auditor or the bank itself (primary source) | Zengin incident report, ECB annual report, report by the UK National Audit Office (NAO) |
| **B** | Industry association, notice to participants, or reliable reporting | Exchange notices, association news |
| **C** | Vendor or consultancy with an interest in the case; discount accordingly | Product case studies, press releases |

### Terms

| Term | Meaning |
| --- | --- |
| **ISO 20022** | International standard of models, dictionaries and definitions for financial messages. XML is a major syntax for it, not the standard itself |
| **MT** | Swift's older message format. MT103 is a customer transfer |
| **MX** | A message in ISO 20022 format |
| **pacs.008** | Customer transfer |
| **pacs.009** | Transfer between financial institutions |
| **camt.053** | Account statement |
| **RTGS** | Real-time gross settlement. A central bank settles large payments one by one, with finality |
| **FMI** | Financial-market infrastructure: shared systems such as payment systems and clearing houses |
| **CBPR+** | Common ISO 20022 usage rules for cross-border payments over Swift |
| **HVPS+** | Common ISO 20022 usage rules for national high-value payment systems |
| **Like-for-like** | Moving to the ISO 20022 format while carrying only what MT carried. Often a first stage |
| **Enhanced data** | Additional data such as legal entity identifiers (LEI), purpose codes and structured addresses |
| **Truncation** | Loss of rich ISO 20022 data when it is converted into the limited fields and lengths of MT |
| **Big bang** | All participants switch at the same time |
| **Coexistence** | Old and new formats are both accepted for a limited time |
| **Waves** | Groups or functions switch one after another |
| **Payment hub** | Processing shared by several payment channels and schemes |
| **Canonical Data Model** | One internal format into which every external format is converted |
| **UETR** | Unique identifier that follows a single transfer along its whole route |
| **Go/No-Go** | Decision to proceed or postpone, made against criteria set in advance |
| **Dress rehearsal** | Rehearsal with the same procedures and staff as the real event |
| **Fallback** | Continuing business by an alternative means |
| **Rollback** | Reversing a change or a route. Neither fallback nor rollback automatically reverses settled payments |

### What is not known

- **Cost, effort, vendors and technology** are mostly unpublished. The exceptions are the UK (GBP 431 million, more than 450 staff at peak, Accenture) [37], the P27 headcount [57], Canada (IBM and SIA) [74] and Zengin (NTT DATA) [3].
- **Canonical models** are not explicitly confirmed by any primary source ([4.3](#43-payment-hubs-and-canonical-models)).
- **Benefits** cannot be verified. No publication allows a check of straight-through processing (STP) rates, savings or improvements against fraud.
- **Asia** has four open points:
  - The date on which Phase 1 of the MEPS+ ISO 20022 migration went live. MAS blocks automated retrieval. MEPS+ itself dates from 2006 [12].
  - A primary HKICL source for CHATS.
  - An explicit statement that BI-FAST uses ISO 20022.
  - The status of India's NEFT.
- **Access** was limited for some sources. Some Swift and P27 pages were checked through the Wayback Machine. Paid Nikkei xTECH articles that were not read are excluded. Much of the technology information on MUFG and NatWest has confidence C.

## 2. Summary

1. **Moving messages is different from renewing a whole system.** The Bank of Japan's foreign-exchange yen settlement [7] and Thailand's BAHTNET [15] mainly changed messages. The UK [33][37] and the ECB [29][30] also rebuilt ledgers, settlement engines and connectivity ([4.1](#41-message-adoption-versus-whole-system-modernization)).
2. **There are four main ways to migrate** ([4.2](#42-migration-approaches)):
   - a big bang, as in Fedwire [25] and T2 [29];
   - a period of coexistence, as in CBPR+ [50] and Australia's HVCS [19];
   - waves of participants, as in Australia's four groups [20] and BI-FAST [71];
   - one layer or service at a time, as in SIX [44][46] and the UK [34].
3. **Truncation needs an explicit answer.** Australia required messages to be passed on unchanged, with no conversion by the operator [17]. The UK agreed in a memorandum of understanding (MoU) how to handle inquiries about lost data [36]. Swift's Transaction Manager keeps complete central copies and restores lost data downstream for eligible transactions [52][54].
4. **Governance can be a greater risk than technology.** Zengin formally named supplier management, the effectiveness of its business continuity plan (BCP) and staffing as problems [3]. P27, a project of six banks, was cancelled after its premises changed [57].
5. **Adoption is published; benefits rarely are.** After coexistence ended, 97% of Swift payment instructions were in ISO 20022 [50]. HVCS reached about 50% by count after one year [19]. The UK's GBP 431 million programme was judged value for money [37]. No published figure allows STP gains or cost savings to be verified.
6. 💡 **Four practices suit the scenario's evidence and monitoring agents** ([section 6](#6-implications-for-the-alliance-scenario-analysis)):
   - testing by each participant (ECB [28], Fedwire [23]);
   - production-like rehearsals (ECB [30], UK [37]);
   - declaring in advance when to roll back and when to fix forward (Fedwire [26]);
   - tracking adoption wave by wave (Australia [19][20]).

## 3. Comparison

The overview lists all 15 cases. Sections 3.1 and 3.2 then tell ten of them one by one, and [section 5](#5-five-detailed-cases) tells the other five in more depth. Section 3.3 compares scale, duration and cost.

### 3.0 Overview

"Type" shows what changed. **Message** means the message format. **Whole** means the settlement engine, ledger and connectivity as well. **Bank** means one bank's own processing.

| # | Case | Region | Institution | Type | Migration | Result | Confidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [C1](#d1-zengin-shared-connection-upgrade-complete-outage-and-layered-renewal) | Zengin: ZEDI, the 2023 incident and the next system | Japan | System shared by banks | Message (ZEDI only), whole (next system) | Full renewal about every 8 years; old and new connections coexist | Incident occurred; next system planned | A |
| [C2](#c2-boj-net-foreign-exchange-yen-settlement-japan) | BOJ-NET foreign-exchange yen | Japan | Central-bank RTGS | Message | One business area at a time, then periodic revisions | Running since 2015 | A |
| [C3](#c3-mufg-foreign-remittances-japan) | MUFG foreign remittances | Japan | Bank | Bank | Sending first; receiving converted in-house, then native | In progress | A/C |
| [C4](#c4-mas-meps-singapore) | MAS MEPS+ | Singapore | Central-bank RTGS | Message, then whole | Two stages, each a big bang | Plan published; go-live unconfirmed | A |
| [C5](#c5-bank-of-thailand-bahtnet-thailand) | BOT BAHTNET | Thailand | Central-bank RTGS | Message | Big bang required by circular | 2022 start announced; actual date unconfirmed | A |
| [C6](#c6-rbi-new-rtgs-india) | RBI new RTGS | India | Central-bank RTGS | Whole (newly built) | Full replacement of the old system | Live in 2013 | A |
| [C7](#d3-australian-hvcs-fifty-bank-migration-with-mandatory-receiving-and-optional-sending) | HVCS, with NPP and BECS | Australia | Industry-led high-value payments | Message | Coexistence and four waves | Domestic MT sending ended 2024-09; about 1% remains as MT forwarding of overseas-origin messages | A |
| [C8](#c8-fedwire-funds-service-united-states) | Fedwire Funds Service | US | Central-bank RTGS | Message | One day | Completed 2025-07 | A |
| [C9](#c9-t2-the-successor-to-target2-euro-area) | T2, successor to TARGET2 | Euro area | Central-bank RTGS | Whole | Big bang over a weekend | Live 2023-03 | A |
| [C10](#d2-bank-of-england-nine-year-messagecore-separated-renewal) | Bank of England RTGS and CHAPS | UK | Central-bank RTGS | Whole | Messages first, then core | Completed 2025-04 | A |
| [C11](#c11-lynx-and-real-time-rail-canada) | Lynx and Real-Time Rail (RTR) | Canada | Industry infrastructure | Whole | Two releases and coexistence | Lynx complete; RTR in progress | A |
| [C12](#c12-six-sic-and-swiss-payment-standards-switzerland) | SIX SIC and Swiss standards | Switzerland | Interbank settlement, delegated by the central bank | Whole, plus domestic standards | By layer and by service | Partly complete; RTGS planned for 2026 | A |
| [C13](#d4-swift-cbpr-conversion-compatibility-with-central-data-integrity) | Swift CBPR+ | Global | Whole industry | Message, plus central supporting functions | About 2 years 8 months of coexistence, with conversion | Coexistence ended 2025-11 | A |
| [C14](#d5-p27-and-uk-npa-cancelledpaused-shared-infrastructure) | P27 | Three Nordic countries | Consortium of banks | Whole (new clearing institution) | Planned in stages by country and currency | **Cancelled in 2023** | A |
| [C15](#c15-natwest-and-icon-ipf-united-kingdom) | NatWest with Icon IPF | UK | Bank | Bank (orchestration layer) | One payment scheme at a time | SEPA Instant and others live | A/C |

### 3.1 Cases in Asia and the Pacific

C1 is told in [D1](#d1-zengin-shared-connection-upgrade-complete-outage-and-layered-renewal) and C7 in [D3](#d3-australian-hvcs-fifty-bank-migration-with-mandatory-receiving-and-optional-sending).

#### C2. BOJ-NET foreign-exchange yen settlement (Japan)

**What happened.** The Bank of Japan's new BOJ-NET went fully live in 2015-10. Foreign-exchange yen settlement and other operations have used ISO 20022 since 2015. In 2025-11 the messages were revised to align with CBPR+ and HVPS+ [7]. The messages covered are those for foreign-exchange yen settlement and overseas deposits, which are part of current-account operations [7].

The bank introduced the format one business area at a time and has revised it periodically since. It publishes message specifications in advance, with a requirements document that sets out the differences from CBPR+ [7].

**Why.** The messages have to interoperate with cross-border payments that travel over Swift [7]. Frequent revisions then became a burden of their own. The bank responded by shortening tests, removing manual input screens in favour of automatic links, and briefing IT vendors [7].

**Result.** The service has run since 2015. An ISO 20022 working group, set up in 2022, discusses practice and tracks how ready the banks are [7].

**💡 Lesson.** When a standard changes often, automatic links are a better fit than manual screens.

**Limits of the source.** It is unconfirmed whether ISO 20022 covers the whole core of BOJ-NET [7]. Architecture, scale, duration and quantified benefits are also unconfirmed. Sources: [7][8], confidence A.

#### C3. MUFG foreign remittances (Japan)

**What happened.** MUFG Bank is moving foreign remittances in Japan to ISO 20022 in two halves. Sending moved in 2023–2025, and a new receiving system is due in 2026-12 [9][10]. The work covers the channels that accept remittance requests as well as sending and receiving [9][10].

Outgoing messages went native first. Until 2026-12, incoming MX messages are converted to MT inside the bank under Swift's rules. The bank tells customers that information over the length limit is only partly displayed [10]. For accepting remittance requests it adopted SurFIN, a software service from BIPROGY (confidence C) [11].

**Why.** The bank wanted stronger anti-money-laundering (AML) controls and more efficient processing. MT put the beneficiary's name and address in a single field [9]. More data also means more to enter. Input screens therefore show mandatory fields that depend on the country and purpose, and Swift's prevalidation API fills in the bank identifier code (BIC), which is often entered wrongly (confidence C) [11].

**Result.** The migration is in progress. Customers received notices in stages and an FAQ [9][10]. No quantitative result is published; the vendor claims a contribution to efficiency (confidence C) [11].

**💡 Lesson.** It is practical to migrate sending and receiving at different times. While conversion is in use, customers need to be told what may be lost.

**Limits of the source.** Cost and volume are unconfirmed. The bank's own notices [9][10] have confidence A, but the technology details come from the vendor [11], confidence C.

#### C4. MAS MEPS+ (Singapore)

**What happened.** The Monetary Authority of Singapore (MAS) studied ISO 20022 adoption with Swift in 2019–2020 and published the plan in 2021-06 [12][13]. MEPS+ itself has run since 2006 [12]. The study compared a simple big bang, two stages and three stages. It chose two stages, each of them a big bang [13].

- Phase 1, "Like-for-Like++", moves payments [13].
- Phase 2, "MEPS+ NextGen", moves both payments and securities to ISO 20022 with mandatory enhanced data [13].

A joint steering committee of MAS and Swift met monthly [13]. Message specifications were published in Swift's MyStandards, and the usage guides were aligned with the domestic instant-payment system (FAST) and the exchange (SGX) [13]. In a readiness survey, 88% of participants responded. They could also test on their own in a Readiness Portal [13].

**Why.** MAS wanted to align its MT-based RTGS with international standards. The system covers domestic and international payments and delivery-versus-payment (DVP) settlement of securities [13].

**Result.** Phase 1 was moved to 2022-06 to follow changes in overseas timelines [13]. No outcome is confirmed.

**💡 Lesson.** Other joint migrations can use the same procedure: compare the options side by side, then choose a middle course based on a survey of participants' readiness.

**Limits of the source.** The report describes the design stage. The actual go-live date is unconfirmed. Sources: [12][13], confidence A.

#### C5. Bank of Thailand BAHTNET (Thailand)

**What happened.** The Bank of Thailand issued circular SorRorKhor 8/2565 in 2022-07 [15]. It lists the messages to be used, including pacs.008, pacs.009, pacs.009.COV, camt.053 and camt.054 [15]. It takes effect on the day the ISO 20022 version of BAHTNET starts, so all participants switch together [15]. On an application form, each participant chooses which message types it will receive over Swift [15].

**Why.** The bank wanted to standardize the messages of its high-value payment system, to improve STP and interoperability [15].

**Result.** The start was announced for 2022. The actual date and any benefits are unconfirmed.

**💡 Lesson.** Fixing the list of messages in a legal document keeps the scope of each participant's work stable.

**Limits of the source.** The official project page has categories for tests and training videos, but their contents were not checked [14]. Architecture, difficulties and scale are unconfirmed. Sources: [14][15], confidence A.

#### C6. RBI new RTGS (India)

**What happened.** The Reserve Bank of India (RBI) opened a new RTGS in 2013-10. It replaced the previous system, which dated from 2004, in full [16]. RBI itself describes it as reportedly the first RTGS in the world to be built on ISO 20022 [16]. Participants connect through a dedicated terminal, a Web API or a remittance-entry module [16].

**Why.** The system handles high-value payments between banks, and RBI wanted better management of liquidity and queues [16].

**Result.** The system went live in 2013. Quantified benefits are unconfirmed.

**💡 Lesson.** A newly built system can use ISO 20022 natively from the start and needs no conversion layer.

**Limits of the source.** The vendor, data integration, difficulties, testing and scale are unconfirmed. The case rests on one source: [16], confidence A.

### 3.2 Cases in Europe, the Americas and worldwide

C10 is told in [D2](#d2-bank-of-england-nine-year-messagecore-separated-renewal), C13 in [D4](#d4-swift-cbpr-conversion-compatibility-with-central-data-integrity) and C14 in [D5](#d5-p27-and-uk-npa-cancelledpaused-shared-infrastructure).

#### C8. Fedwire Funds Service (United States)

**What happened.** The Federal Reserve moved Fedwire Funds Service to ISO 20022 in a single day, 2025-07-14, with no coexistence [24][25]. It had proposed three stages in 2018 and a one-day switch in 2021, and made its final decision in 2022 [24][25]. The messages include pacs.008, pacs.009, camt.052 and camt.110, and their specifications are distributed through MyStandards [23]. Participants had to send and receive enhanced data from the first day, and the operator offers no conversion [23][26]. Addresses are planned to become structured or hybrid in 2027-11 [23][26].

Preparation relied on testing and visible readiness [23][26]:

- Tests ran in three steps: a portal that checks formats, a test environment, then Saturday tests in production.
- Users above a certain size had to attest that they had finished testing.
- A public dashboard showed how ready the industry was.
- The Go/No-Go decision came two weeks before the switch.
- After go-live, problems were to be fixed forward, with no return to the old format.

**Why.** Fedwire carries over USD 4.7 trillion a day. The aims were alignment with overseas systems and better data for AML and fraud control [23]. The Fed dropped the staged plan to lower cost and simplify testing [24]. The date later slipped because the work competed with the instant-payment service FedNow for resources, and because the switch had to avoid change freezes around holidays, month-end and year-end [24][27].

**Result.** The Fed announced completion on 2025-07-15 [25].

**💡 Lesson.** An operator that gives up staging has to compensate with deep testing and visible readiness. It should also declare in advance the deadline for deciding to roll back, and the fix-forward rule that applies after go-live.

**Limits of the source.** The internal technology is unconfirmed [23], and so are quantified benefits. Sources: [23]–[26], confidence A; [27], confidence B.

#### C9. T2, the successor to TARGET2 (euro area)

**What happened.** The Eurosystem replaced TARGET2 with T2 over one weekend, and T2 went live on 2023-03-20 [28][29]. Four central banks developed it [30]. The project had started in 2017-12, with go-live planned for 2022-11 [28][29].

T2 joins real-time settlement (RTGS) with central liquidity management (CLM). It also uses shared components, including a single access point (ESMIG) and common reference data (CRDM). Messages moved from MT to the ISO 20022 families pacs and camt [30]. T2S, the securities service, was upgraded ahead of the others in 2022 [29][30]. T2 shares ISO 20022 with T2S, TIPS and ECMS, and participants can choose among several connectivity providers [30].

Tests ran in three steps: the Eurosystem, each central bank, then users. The Eurosystem also rehearsed the whole cutover, following a written playbook [30].

**Why.** The aim was to consolidate TARGET2 and T2S. The system handles about EUR 2.2 trillion a day [29][30]. Go-live slipped by four months because users had not finished testing, the test environment had outages and the software had defects [28][30].

**Result.** Technical availability was 100% in 2023 [30]. That figure does not mean there were no incidents: the same year saw 84 incidents, rejected payments on launch day and a delayed opening on the next business day [30]. On 2025-02-27 a storage failure stopped T2 for about 10 hours [31]. Availability in 2025 was 99.8% [32]. Defects found after launch are fixed in regular releases [28][30].

**💡 Lesson.** Shared components are efficient, but one failure can reach several services at once. The redundancy of shared components is therefore what most needs testing.

**Limits of the source.** The accounts come from the system's own operator. Cost, savings and STP gains are unconfirmed. Sources: [28]–[32], confidence A.

#### C11. Lynx and Real-Time Rail (Canada)

**What happened.** Payments Canada replaced its high-value system, LVTS, with Lynx in two releases [39]. Release 1, in 2021, brought a new risk model and a new platform. Release 2 brought full ISO 20022 support. It was deployed in 2022-11 and activated in 2023-03. Coexistence ended in 2025-11 [39][40][41].

IBM and SIA (now Nexi) supplied Lynx [74]. Release 1 was tested for five months with stakeholders and 16 participants, who also identified fallback methods [74]. During coexistence, Payments Canada set adoption targets and ran a working group [74][41]. The separate Real-Time Rail (RTR) uses ISO 20022 from the outset, and its suppliers are CGI, IBM and Interac [41][42].

**Why.** The programme had two aims: to replace LVTS and to build a real-time rail [39][42]. When overseas schedules slipped, Payments Canada separated the technical deployment of release 2 from its activation for business [40].

**Result.** MX passed 98% in 2025-10, and the move was complete in 2025-11 [41]. RTR is planned for the fourth quarter of 2026 [43].

**💡 Lesson.** Separating deployment from activation makes a project more resilient to schedule changes elsewhere. Coexistence is easier to manage with adoption targets.

**Limits of the source.** The data model, conversion and links to existing systems are unconfirmed. The RTR date is a plan, not a result. Sources: [39]–[43][74], confidence A.

#### C12. SIX SIC and Swiss payment standards (Switzerland)

**What happened.** SIX Interbank Clearing runs SIC, which settles both high-value and retail payments, on behalf of the Swiss National Bank. It has changed the system in layers [44][45][46]:

- SIC4 started in 2016, and the QR-bill in 2020.
- Instant payments started on SIC5 in 2023–2024.
- RTGS is planned to move to SIC5 in 2026.

Messages followed a similar order: between banks first, then between customers and banks, then payment slips [44][48]. The Swiss Payment Standards extend ISO 20022 to messages between customers and banks, such as pain.001 and camt.053 [47]. An industry body, PaCoS, revises the standards every year, and a portal lets users validate messages [47][49].

Participants connect through SIX's own gateway or through Swift. The dedicated network, SSFN, uses SCION technology, and Mini-SIC is the backup [44]. Participants must test each annual release, and the duty to receive instant payments was phased in [44][46].

**Why.** The aims were to standardize and to cut costs across high-value and retail payments, and to offer instant payments around the clock [44][46]. Security also led to a change: replies that reject an invalid message no longer return the original data [49].

**Result.** The work is partly complete. When instant payments launched, about 60 institutions took part, covering more than 95% of retail payments [46]. The old payment slips were withdrawn in 2022-09 [48].

**💡 Lesson.** Extending the change from banks to customers and then to paper lets everyone take part at a manageable pace. New infrastructure can start with a new service.

**Limits of the source.** The RTGS move is a plan in these sources. A cost reduction was an aim, and no figure is confirmed. Sources: [44]–[49], confidence A.

#### C15. NatWest and Icon IPF (United Kingdom)

**What happened.** NatWest Group announced in 2023-09 that it had adopted the Icon Payments Framework (IPF) [60]. It is moving payment schemes one by one onto an orchestration layer built with IPF. The scope is SEPA, including SEPA Instant, and CHAPS (confidence C) [61].

IPF is a low-code framework. Flows are defined in low code, so engineers can concentrate on links to existing systems [60]. The vendor reports a stack of IPF, MongoDB, Kafka and AWS, with 16 services for SEPA and CHAPS (confidence C) [61].

**Why.** The bank wanted to modernize payment processing and align it with ISO 20022 [60]. Modules for each scheme helped it meet regulatory deadlines. New technology required new skills, and the bank ran three rounds of IPF training (confidence C) [61].

**Result.** SEPA Instant runs across the whole bank (confidence C) [61].

**💡 Lesson.** A framework can keep a bank in control of its system, provided the bank invests in its own skills and training.

**Limits of the source.** Cost and any canonical data model are unconfirmed. The bank's announcement [60] has confidence A. The technical account and the result come from the vendor [61], confidence C.

### 3.3 Scale, duration and cost

"Unconfirmed" means that no public figure was found. The figures measure different things, so compare orders of magnitude only.

| # | Scale | Duration | Cost and effort |
| --- | --- | --- | --- |
| C1 | 14 banks moved to RC23; 10 were affected by the incident [3] | Full renewal about every 8 years [5] | Unconfirmed |
| C2 | Unconfirmed | Unconfirmed | Unconfirmed |
| C3 | Unconfirmed | 2023 to 2026-12 [9][10] | Unconfirmed |
| C4 | More than 60 direct participants [12] | Study 2019–2020; go-live unconfirmed [13] | Unconfirmed |
| C5 | Unconfirmed | Unconfirmed | Unconfirmed |
| C6 | Unconfirmed | Unconfirmed | Unconfirmed |
| C7 | 50 institutions [18] | About 4 years from consultation to go-live [18] | Dedicated team for more than 3 years; cost unconfirmed [18] |
| C8 | Over USD 4.7 trillion a day [23] | About 7 years from first notice to go-live [23][24] | Unconfirmed |
| C9 | 956 direct participants; about EUR 2.2 trillion a day; about 400,000 transactions on the first day [29][30] | About 5 years 3 months [29][30] | Unconfirmed |
| C10 | 38 direct CHAPS participants; about GBP 790 billion a day [37] | About 9 years [37] | GBP 431 million; more than 450 staff at peak [37] |
| C11 | Lynx in its first year: over 12 million payments worth CAD 115 trillion, about 50,000 a day [74] | Lynx from 2021 to 2025-11 [39][41] | Unconfirmed |
| C12 | In 2024: 1.007 billion payments worth CHF 57 trillion, 295 participants [44] | From 2016, still in progress [44] | Unconfirmed |
| C13 | Worldwide | About 7 years, 2018 to 2025 [50] | Unconfirmed |
| C14 | Six banks, for 27 million people in the Nordic countries [55][57] | About 6 years from founding to closure [55][59] | Investment unconfirmed; 70 employees when the application was withdrawn [57] |
| C15 | 16 services (confidence C) [61] | Adopted in 2023 [60] | Unconfirmed |

## 4. Cross-case themes

### 4.1 Message adoption versus whole-system modernization

Changing messages puts most of the work on participants. Renewing the whole system also puts the operator's core at risk. In the table, the examples are sourced facts. The other rows are **💡 Analysis**.

| Aspect | Messages only | Whole-system renewal |
| --- | --- | --- |
| What changes | Message formats and fields; how participants send and receive | The same, plus settlement engine, ledger, liquidity management, connectivity and operations |
| Who bears the main risk | Participants, who must change their systems | The operator, who rebuilds the core, and participants |
| Examples | BOJ foreign-exchange yen [7], BAHTNET [15], Fedwire [23], HVCS [17], CBPR+ [50] | T2: RTGS, liquidity and shared components together [30]. UK: messages, then core [37]. Lynx: platform, then messages [39]. India: newly built [16] |
| Benefit | International consistency and richer data, but only if participants use the data | The same, plus resilience, 24-hour operation and new services. The NAO found that the UK met its five objectives [37] |

The order of the two changes differed. The UK moved messages in 2023-06 and the core in 2025-04 [37]. Canada changed the platform in 2021 and messages in 2023 [39][40]. The ECB did both at once, after a four-month delay [28].

💡 No single order is right for everyone. The safeguard shared by the UK and Canada is that messages and core were switched on different days.

### 4.2 Migration approaches

Six approaches appear in the cases, and one programme can combine several. Benefits and cautions are **💡 Analysis**, except for the reasons the Fed itself gave [24].

| Approach | Method | Examples | Benefit | Caution |
| --- | --- | --- | --- | --- |
| ① Big bang | Everyone switches on the same day | Fedwire [24], T2 [29], BAHTNET [15] | No dual operation and a single test target. The Fed cited lower cost and simpler testing [24] | A failure affects everyone, so deep testing and Go/No-Go criteria are essential |
| ② Coexistence | Old and new formats both work for a time | Swift, about 2 years 8 months [50]; HVCS [19]; Lynx [41] | Participants move at their own pace | Dual operation costs money, and conversion truncates data |
| ③ Participant waves | Groups of participants switch in turn | HVCS, four groups [20]; BI-FAST, first 21 institutions [71]; Swift Transaction Manager, 19-bank pilot [54] | Problems found by early groups help later ones | Old and new formats must work between groups |
| ④ Layers or services | Functions move separately | SIX: interbank, then customers, then slips, and instant payments before RTGS [44][48]. UK: messages, then core [37]. Next Zengin: relay computers and API gateway side by side [5] | Each change is smaller | The whole takes longer; the UK took about 9 years [37] |
| ⑤ Receive before send | Everyone must receive first; sending is optional | HVCS [17] | No one sends a new-format message that the other side cannot receive | Receivers must be fully ready early |
| ⑥ By line of business in one bank | Outgoing and incoming payments move at different times | MUFG: sending first, incoming messages converted in-house [10] | Changes that customers see are finished first | Data loss during conversion must be disclosed |

**Safeguards used around the cutover.** These are sourced facts.

- **Deciding whether to go.** Fedwire set a Go/No-Go decision two weeks ahead, plus a change freeze [23]. The UK used readiness criteria [37].
- **Proving that users are ready.** The ECB postponed because user tests were incomplete [28]. Fedwire required larger users to attest that they had completed testing [23].
- **Rehearsing.** The ECB rehearsed the whole cutover [30], and the UK rehearsed with users [37].
- **Comparing old and new.** The UK ran the same transactions through both systems [37].
- **Preparing alternatives.** CHATS warned participants that the switch might return to MT on the day before (confidence B) [70]. Canada identified fallback methods during five months of testing [74].
- **Fixing forward.** Fedwire stated that, once in production, it would fix problems in place and not return to the old format [26].
- **Supporting users after go-live.** The UK provided three months of intensive support, known as hypercare [37].

### 4.3 Payment hubs and canonical models

None of the primary sources for the 15 cases uses the term "Canonical Data Model". The table shows the closest public evidence.

| Case | Public evidence | Assessment |
| --- | --- | --- |
| T2 | Several services share one access point (ESMIG) and common reference data (CRDM) [30] | Common platform; no explicit canonical model |
| Swift | Transaction Manager keeps complete central copies and restores lost data, except after contingency conversion [52][54] | 💡 In function, close to a transaction record for the whole industry |
| SIX | An annually revised standard (SPS) covers both interbank and customer-to-bank messages [47] | 💡 Works as a common data specification for the country |
| NatWest | Schemes move onto IPF orchestration (confidence C) [61] | Hub confirmed; canonical model unconfirmed |
| Next Zengin | A mission-critical layer, an agile layer and an API gateway [5] | Layers explicit; canonical model unconfirmed |
| Others: C2–C8, C10, C11, C14 | — | Unconfirmed |

💡 Many infrastructures use ISO 20022 itself and run no conversion hub. Fedwire decided against conversion because it would delay adoption [26], and Australia prohibited it [17]. The choice of a canonical model or a hub is therefore often a question inside each participating bank, as at NatWest [60].

### 4.4 Data quality, loss and consistency

The cases use seven methods to keep data complete and consistent.

| Method | What it does | Cases |
| --- | --- | --- |
| No conversion | Passes messages on unchanged, which removes the source of loss | HVCS [17]; Fedwire, where the operator does not convert [26] |
| Agreements on loss | Set conversion priorities, how to supply lost data (MT199) and how to handle inquiries | CHAPS MoU [36] |
| Marking and restoring | Marks what was lost and restores it downstream from a central copy | Swift [52][54] |
| Structure at the origin | Makes required fields mandatory on input screens and checks bank codes through an API | MUFG (confidence C) [11], Swift addresses [53] |
| Mandatory validation and testing | Uses validation portals and attestations that testing is complete | Fedwire [23], MAS [13], SIX [47] |
| Comparison of old and new | Runs the same transactions through both, and compares tables that were not changed as well | UK [37], Zengin's remedy [3] |
| Phased obligations | Makes enhanced data mandatory by a deadline and rejects messages that do not comply | UK [34], Swift [53], SIX [47] |

💡 Loss comes from conversion or from data that was unstructured at the origin. An operator that stops converting does not thereby improve the data held by customers and core banking systems. Swift says addresses can be fixed only at the origin [53].

### 4.5 Architecture trade-offs

Benefits and risks are **💡 Analysis**. The cited facts and numbers illustrate them; they do not establish cause.

| Choice | Gain | Risk or cost | Cases |
| --- | --- | --- | --- |
| Big bang or coexistence | Big bang: simplicity and lower cost. Coexistence: flexibility for each participant | Big bang: failure on the day affects everyone. Coexistence: dual operation and data loss | Fedwire [24], Swift [50] |
| Conversion by the operator, or none | Conversion helps participants who are late | Conversion loses data and costs money. Swift now charges for it [52] | Australia [17], Fedwire [26], Swift [52] |
| Common components | Efficiency and unified liquidity | One failure reaches several services. T2 stopped for about 10 hours in 2025 [31] | ECB [30][31] |
| Buy or build | Building gives a better fit and more control | Building tends to need more development and testing (see below) | UK [37], NatWest's framework [60], MUFG's software service [11] |
| One central infrastructure | Scale and cross-border integration | Regulation, governance and agreement among key users become harder, and the project may be cancelled | P27 [57], NPA [65][66] |
| Enhanced data from day one, or phased in | Day one: value arrives early. Phased: slower users can keep up | Phasing takes longer | Fedwire [23], UK [34] |

The UK chose to build. Its programme ran about 18 months late and cost 15% more than approved. The ECB's schedule change was one of the reasons for the delay, and the source does not show that building in-house caused it [37].

### 4.6 Verified outcomes and lessons

**Completed migrations.** T2 in 2023-03 [29], HVCS in 2024-09 [20], the UK in 2025-04 [37], Fedwire in 2025-07 [25], Lynx in 2025-11 [41] and CBPR+ in 2025-11 [50].

**Adoption.** Swift reached 97% on 2025-11-24 [50]. Lynx passed 98% in 2025-10 [41]. HVCS reached about 50% by count after one year [19].

**Value and stability.** The NAO judged the UK programme value for money [37]. T2's 100% technical availability in 2023 [30] does not mean a year without incidents ([C9](#c9-t2-the-successor-to-target2-euro-area)). Gains in STP, savings, and improvements in fraud or AML control are rarely published.

**💡 Lessons.**

1. **Treat postponement as a safeguard and set its criteria in advance.** The ECB postponed by four months [28]. Fedwire moved from 2023-11 or later to 2025-03, then to 2025-07 [24][27]. The UK was about 18 months late [37].
2. **Plan for schedule conflicts between infrastructures.** The ECB's change added about GBP 23 million to UK costs [37].
3. **Look after suppliers, the BCP and staffing.** They determine the quality of a shared system, as Zengin's four issues show [3].
4. **Settle licences, key payment flows and settlement access early.** P27 failed on such premises [57].
5. **Plan how the data will be used.** ISO 20022 adoption alone does not create value. Value comes from screening, reconciliation and customer service further downstream. Data converted to MT cannot provide it [52].

## 5. Five detailed cases

These five were selected for their technical relevance and their closeness to the scenario.

- **D1, Zengin (C1)** is the closest to a gateway shared by banks. Its primary sources explain causes and remedies in detail.
- **D2, Bank of England and CHAPS (C10)** separated messages from the core. A public auditor covered data loss, testing, cost and delay.
- **D3, HVCS (C7)** is a joint migration by an industry of 50 participants. It combines waves, mandatory receiving and unchanged pass-through, and it published adoption data.
- **D4, Swift (C13)** describes conversion and data integrity in the most concrete terms.
- **D5, P27 (C14) and the UK NPA (supplementary)** are shared infrastructures that were cancelled or paused. They offer lessons on governance.

What the cases mean for the scenario is in [section 6](#6-implications-for-the-alliance-scenario-analysis).

### D1. Zengin: shared connection upgrade, complete outage and layered renewal

**What happened.** The Zengin System relays and clears domestic transfers for almost all deposit-taking institutions in Japan. Banks connect to it through relay computers (RC). Over the holiday weekend of 2023-10-07–09, 14 banks replaced the RC17 model, whose maintenance period was ending, with RC23 [3].

On the next business day, 10-10, nine banks stopped at about 08:35. All nine used the function that adds and checks the domestic-transfer operating cost. One more bank stopped at about 09:43 [3]. In total, 10 banks lost all tele-transfers [3].

Recovery took until 10-12. The first workaround was abandoned after errors in testing. The second set the operating cost to a flat JPY 0 and worked at 03:30 on 10-12 [3].

**Why.** An operating-system change required one of four tables to be expanded. The workspace into which all four tables are loaded was not expanded with it. This corrupted the start-up files and the values in shared memory. Manufacturing staff alone had decided how to change the program [3].

Several weaknesses made recovery harder. The alternatives, file transfer and electronic media, could not handle all transactions and needed the operating cost entered by hand. Recovery priorities and a deadline for moving to the alternatives had not been agreed in advance. No one had trained for a simultaneous failure in Tokyo and Osaka [3].

**Result.** The operator named four issues [3]:

- Supplier management was insufficient, both in reviewing design and tests and in weighing the risk of particular calendar days.
- The BCP, including those of member banks, was not effective enough. Triggers, detailed rules and drills were lacking.
- The crisis-management organization was weak.
- There were too few IT staff and too little organizational strength.

It then changed how work is done. Detailed designers now take part in decisions on changes, and tables that were not changed are compared as well [3]. Connectivity is tested with data equivalent to real transactions. Recovery priorities and fallback deadlines are agreed in advance, and unannounced drills assume a simultaneous failure in Tokyo and Osaka [3][4]. Progress is published regularly [4].

**What comes next.** ZEDI went live in 2018-12 and the seventh-generation system in 2019-11. The basic policy for the next system dates from 2023-03 [1][2][3][5]. The plans cover three areas:

- *Architecture.* Today's mainframes run in Tokyo and Osaka at the same time, with NTT DATA as developer and service provider [3][5]. The manufacturer will stop selling them in 2030 and end support in 2035. The RC connection is proprietary and tightly coupled, which limits flexibility. The next system will have two layers. The mission-critical layer moves to open technology and stays on-premises. The agile layer runs on-premises or in the cloud. RC and an API gateway will coexist for a time, and by 2035 the API gateway will be the only connection [5].
- *Timing.* The system has been fully renewed about every 8 years [5]. Under the 2025-01 roadmap, the seventh system is extended to 2028-05, and the eighth runs from 2028-05 to 2033-05 [6].
- *ISO 20022.* The core services, tele-transfers and the new file transfer, do not use it. Only the additional information in business-to-business (B2B) transfers does. ZEDI carries it as XML, alongside the fixed-length format [1]. The roadmap assumes ISO 20022 for interoperability with other countries. It also calls for careful study of the cost to society, because companies and government offices across the country would be affected. The Swift migration drove some institutions out of foreign exchange, so it also asks for a check on whether every institution could take part [6].

**💡 Lesson.** Upgrading a shared connection device can by itself stop whole banks.

- Plan it as carefully as a message migration, with waves, a chosen date and a fallback. Avoid the day after a holiday.
- Agree recovery priorities and the fallback deadline beforehand.
- The cost of migration can itself keep some banks from taking part. Show how ready each bank is and support it, in addition to checking technical compatibility [6].

**Limits of the source.** The accounts come from the operator and its supplier. The budget and any quantified benefit are unconfirmed. Sources: [1]–[6], confidence A.

### D2. Bank of England: nine-year message/core-separated renewal

**What happened.** The Bank of England announced the renewal of its RTGS in 2016. CHAPS messages moved to ISO 20022 on 2023-06-19, and the new core ledger went live on 2025-04-28 [33][37]. The programme was designed so that the system could keep running at each intermediate stage. The message change itself was a big bang [34][37].

- **Messages.** They moved to pacs.008, pacs.009, pacs.004, camt.053 and others. A planned like-for-like stage was cancelled in 2022-01, so participants received enhanced data from the outset. Sending enhanced data (purpose codes, LEIs and structured addresses) was optional at first and becomes mandatory in steps between 2025 and 2027 [34][35].
- **Build or buy.** The Bank chose to build, after a procurement by competitive dialogue [37]. Accenture handled the settlement engine, the core ledger and overall integration. The system is cloud-native and hosted internally [37][38].
- **Safeguards.** The old and new systems processed the same transactions so that results could be compared. Users joined the rehearsals. Major users had to provide external assurance and attestations by their management. The Go decision used readiness criteria, and hypercare lasted three months [37].

**Why.** The RTGS settles about GBP 790 billion a day. It ran on a mainframe dating from 1996, which had a nine-hour outage in 2014 [37].

Two difficulties followed. CBPR+ moved to ISO 20022 while CHAPS still used MT, so loss of rich data was unavoidable. About 37 institutions, including the major participants, signed a nonbinding MoU in 2022. It set conversion priorities, required lost data to be supplied by MT199 and strengthened the handling of inquiries [36]. The schedule also slipped. It clashed with the ECB's, and in 2024 defects led to longer testing [37].

**Result.** The approved cost was GBP 375 million and the actual cost GBP 431 million, or 15% more. About GBP 23 million of that came from the ECB's schedule change. The plan was revised four times, and the delay was about 18 months [37].

The NAO confirmed that all five objectives were met: resilience, access, interoperability, functionality and end-to-end risk in CHAPS. It judged the programme value for money [37]. The system processed 9.4 million payments in its first three months (confidence C) [38].

**💡 Lesson.**

- Messages weigh on participants, and the core weighs on the operator. Changing them separately makes problems easier to trace.
- Making everyone receive enhanced data first, and phasing in sending, balances compatibility with data quality.
- Agreements and inquiries between participants complement the technical handling of data loss.
- Schedule conflicts with other infrastructures are a risk that budgets do not cover.

**Limits of the source.** The source does not show that building in-house caused the delay or the extra cost ([4.5](#45-architecture-trade-offs)). Sources: [33]–[37], confidence A; [38], confidence C.

### D3. Australian HVCS: fifty-bank migration with mandatory receiving and optional sending

**What happened.** The High Value Clearing System (HVCS) had used MT since 1997. The Reserve Bank of Australia (RBA) consulted the industry in 2019–2020 and published its conclusions in 2020-02 [17]. The industry body AusPayNet coordinated the work [18]. HVCS went live with ISO 20022 on 2023-03-20 [18].

- **Receiving was mandatory, sending optional.** Every participant had to receive MX from the first day [17][19].
- **Sending came in four waves.** The last group went live on 2024-09-23, which ended coexistence within Australia [20].
- **The operator converts nothing.** Messages must be passed on unchanged [17]. MT and ISO 20022 ran in parallel in separate closed user groups (CUGs) on Swift [17].
- **Progress was public.** A Migration Monitor appeared regularly [19][20].

**Why.** The aim was to move a high-value system based on MT to the international standard [17]. The industry group PMPG had warned that a like-for-like stage could truncate data. Mandatory pass-through answered this warning and also supports Recommendation 16 of the FATF, the international rule on information that must travel with a payment [17].

**Result.** Adoption rose over the first year [19]:

| Point in time | Share of count | Share of value | Other figures |
| --- | --- | --- | --- |
| First week | 26% | 20% | About 62,000 MX messages worth AUD 138 billion |
| After one year | About 50% | About 40% | Sending banks rose from 15 to 31 |

After 2024-09-23, about 1% of messages were still MT, used to forward MT that originated overseas [20].

The programme had 50 participating institutions and took about four years from consultation to go-live. AusPayNet's CEO called it the largest and most complex programme the organization had run in-house. A small dedicated team worked on it for more than three years [18].

**A contrast in retail payments.** The New Payments Platform (NPP), for retail payments, has been live since 2018 [22]. The older retail system, BECS, was to be retired in favour of NPP by 2030. That target was withdrawn in 2025-12, and the matter is reassessed every six months [21].

**💡 Lesson.** Mandatory receiving removes the first-day risk that a bank cannot read a message. Waves absorb differences in how ready senders are. BECS shows that a fixed retirement date can fail when the alternative is not mature and the industry does not agree.

**Limits of the source.** The vendor and the cost are unconfirmed. Sources: [17]–[22], confidence A.

### D4. Swift CBPR+: conversion compatibility with central data integrity

**What happened.** Swift decided in 2018 to adopt ISO 20022 for cross-border payments. Old and new formats coexisted from 2023-03 to 2025-11-22 [50][51]. The community had set the start for 2023-03-20 to match the ECB after its delay [50][51]. The scope is payment instructions and reporting under CBPR+ [52][53].

Two services kept banks compatible during coexistence.

- **In-flow Translation** creates an MT copy in the network when the receiver's settings call for one. Data is lost in two ways: it overflows the MT field (structured remittance information, for example), or MT has no matching field (the ultimate creditor, for example). Both kinds of loss are marked. The service continues after coexistence and has been charged for since 2026-01 [52].
- **Transaction Manager** keeps a complete copy of the transaction at Swift. It uses the UETR to restore ISO 20022 data downstream, even when MT was used along the way [54]. Transactions that went through contingency conversion for MT senders are excluded [52][54]. It was rolled out in steps: a pilot with 19 banks, limited production, then full scale [54].

Conversion rules are published in MyStandards. When data has been lost, a bank can ask its counterpart for the original through a request for information (RFI) [52][53][54]. Unstructured addresses are rejected from 2026-11. Swift says a structured address can be captured only at the origin, so it offers no contingency for institutions that are late [52][53].

**Why.** The aims were richer cross-border data, more STP and better compliance [50].

**Result.** On 2025-11-24, the first business day after coexistence, 97% of payment instructions were sent in ISO 20022 [50].

**💡 Lesson.**

- Conversion keeps systems compatible and creates no new value from the data. Data that can be corrected only at the origin, such as an address, cannot be repaired by conversion.
- Integrity depends on detecting and recording loss and on access to the original, as well as on the quality of conversion.
- Charging for compatibility encourages native adoption. Agreeing early on who pays for accepting old formats helps prevent delays.

**Limits of the source.** STP rates and Swift's internal technology are unconfirmed. Several sources are archived copies. Sources: [50]–[54], confidence A.

### D5. P27 and UK NPA: cancelled/paused shared infrastructure

**What happened at P27.** Six banks (Danske Bank, Handelsbanken, Nordea, OP Financial Group, SEB and Swedbank) invested in a shared payment platform for 27 million people in the Nordic countries [55][57]. It was founded in 2017–2019 [55][57][59]. The platform was to handle domestic and cross-border payments, instant and batch, in several currencies [55]. It planned to move in stages by country, by currency, and between instant and batch payments [55][58].

In 2019 P27 partnered with Mastercard to build and run it, and planned to settle in TIPS through the Danish central bank [56]. Tests with banks connected to the Swedish service Swish began in 2022 [58][59].

On 2023-04-20 P27 withdrew its application to the Swedish regulator, Finansinspektionen, for a clearing licence. It had 70 employees at the time [57]. The offices in Finland and Denmark closed in 2023-05, and operations closed in 2023-09. P27 remains as the holding company of Bankgirot, whose existing service kept running [58][59].

**Why.** Several premises changed: regulatory requirements shifted, the key payment flow, Swish, was taken out of scope, and the Danish industry chose another solution. The CEO said the vision had been too ambitious and complex, and the schedules optimistic [57].

**What happened at the UK NPA (supplementary case).** Pay.UK's New Payments Architecture (NPA) was a plan to consolidate the UK's interbank payment infrastructure [65]. In 2021-07 the Payment Systems Regulator (PSR) narrowed the scope of the central infrastructure, citing inadequate value and unacceptable delay [66].

The government published its National Payments Vision in 2024-11. In 2025-07 roles were divided: a government committee sets strategy, a committee chaired by the Bank of England handles design, and an industry-owned company handles procurement and funding [67][68]. The contracts with Vocalink were extended to keep the transition stable [69].

**Result.** P27 never went into production [59]. About six years passed between founding and closure [55][59].

**💡 Lesson.**

- Technology was not the only obstacle. Licensing, regulation, key users, procurement and governance undermined both plans. If one premise fails, a replacement across several countries can collapse.
- Before the architecture, settle who decides, who holds the licence, who pays and which payment flows are included. Design a way out as well.
- Both kept the existing infrastructure running during the cancellation or pause, which avoided harm to customers. An old rail that is ready to use is a major fallback.

**Limits of the source.** The amount invested in P27 and the way it would integrate data are unconfirmed. Its primary sources do not confirm the scope of ISO 20022. Sources: [55]–[59] for P27 and [65]–[69] for the NPA, confidence A.

## 6. Implications for the alliance scenario (analysis)

> This whole section is **💡 Analysis**. It covers only what follows for the scenario. Lessons across cases are in [section 4](#4-cross-case-themes).

### 6.1 By agent

| Agent | Facts from the cases | What this means for the design |
| --- | --- | --- |
| Gateway understanding | At Zengin, manufacturing staff decided alone, unchanged tables were not checked and staff were short [3] | List unchanged tables, settings and shared-memory dependencies. Set out the impact of incompatible operating systems and middleware before people judge |
| Conversion testing | Swift marks and restores lost data [52][54]. The UK has an MoU [36]. Australia does not convert [17] | Test detection, recording and inquiry as well as field mapping. Use production-equivalent patterns, as Zengin now does [3] |
| Resilience drills | Zengin had not trained for a failure of both centres, and its fallback was insufficient [3]. At T2, two redundant ports failed and service stopped for about 10 hours [31] | Include failures of both sides and of shared components. Score each bank's capacity in volume and time |
| Cutover monitoring | Fedwire fixes forward [23][26]. CHATS could return to MT the day before [70]. HVCS published adoption [19][20] | Define what can be reversed, when payments become final and which deadlines apply for each rail; do not assume that everything is irreversible. Use figures that may be shared: counts, amounts, participants, rejections and inquiries |
| Evidence assembly | The UK used external assurance, management attestations, comparisons of old and new, and readiness criteria [37]. Fedwire used test attestations [23] | Provide templates for test completion, old/new comparison, recovery in drills and readiness decisions |

### 6.2 Migration/governance

- **Waves.** Receiving first and phasing in sending [17][20] works only if the rail permits coexistence. Zengin's 14 banks do not show a safe upper limit. Size each wave by dependencies, load, staff and calendar [3][24].
- **Changing messages and core together.** Treat this as an exception that needs a review of the extra risk. The UK [37] and Canada [39] kept them apart.
- **Postponement.** Make completed participant tests a condition of going ahead, and set it in advance [28]. Manage dependencies on the schedules of the rail and of Swift [37].
- **Keeping the old rail.** Check who operates it, what the contracts say and who can retire it, as P27, the NPA and BECS show [59][69][21]. Do not assume that the banks or this product control it.
- **Human decisions.** Production operations and rollback stay with the change board (CAB). This matches the scenario, Fedwire [23] and the UK [37].

### 6.3 Residency

Swift's central copies support integrity [54], but that design cannot be carried over to the scenario. The scenario forbids moving payment and customer data out of the country, and allows only anonymized test metrics to be shared.

💡 The originals needed to investigate a loss or answer an inquiry should stay with domestic banks and infrastructure. Only counts and rates should be shared.

### 6.4 Scenario outcomes versus public evidence

The table sets the outcomes expected in the scenario beside what the public cases show. The cases do not prove that AI saves 70% of the effort, that one factor caused a result, or that success can be repeated. Their use is to turn failure conditions into tests. The [comparison of approaches](implementation-approach-comparison.md) maps them to the migration requirements (MR-01–12) and the PRD's user stories (US).

| Expected outcome | Public evidence |
| --- | --- |
| 70% less testing effort | No published reduction rate was found. The scale is visible in the UK's peak of more than 450 staff [37] and Australia's dedicated team of more than three years [18] |
| Proven fallback at every bank | Canada identified alternatives in five months [74]. Zengin's alternatives were insufficient [3] |
| No customer-visible cutover incidents | On T2's launch, payments were rejected because of expired BICs, and the next business day opened late [30] |
| Resilience evidence accepted the first time | The UK used external assurance and management attestations [37]. Fedwire used attestations of completed testing [23] |

## 7. Supplementary cases

Six cases outside the main fifteen support particular points.

| Case | Facts | Point | Sources and confidence |
| --- | --- | --- | --- |
| SEPA (EU) | Regulation 260/2012 set a deadline of 2014-02-01. In 2013-11, 64.1% of credit transfers and 26% of direct debits had moved. The old format was accepted for six more months, with the legal deadline unchanged [62] | Deadlines, buffers and last-minute migration [63] | [62][63][64] A |
| UK Pay.UK NPA | See [D5](#d5-p27-and-uk-npa-cancelledpaused-shared-infrastructure) | Governance of a large consolidation | [65]–[69] A |
| Hong Kong CHATS | HKICL announced a move to ISO 20022 on 2024-04-22, with fallback to MT on the day before. This comes from an exchange's notice to participants [70] | Fallback before the cutover | [70] B; HKICL's primary source was not obtained |
| Indonesia BI-FAST | Started in 2021-12 with 21 institutions and added more in steps [71]. No primary source from Bank Indonesia states that it uses ISO 20022 | Participant waves | [71] A |
| Malaysia RENTAS | Adopted ISO 20022 in 2022-06. The 2024-12 strategy chose near-24-hour operation and APIs, and leaves the liquidity-saving mechanism (LSM) as it is [72] | Narrowing the scope | [72] A |
| South Korea BOK-Wire+ | Officially described as implementing ISO 20022. The completion date is unknown [73] | — | [73] A |

## 8. Sources

Dates are dates of publication or of checking. The confidence levels are explained in [section 1](#confidence-in-a-source). Titles stay in the language in which the source was published.

### Japan

| # | Source | Publisher | Date | Confidence |
| --- | --- | --- | --- | --- |
| [1] | [全銀EDIシステム（ZEDI）とは](https://www.zengin-net.jp/zedi/) | Zengin-Net | — | A |
| [2] | [Zengin System](https://www.zengin-net.jp/en/zengin_net/zengin_system/) | Zengin-Net | — | A |
| [3] | [全国銀行データ通信システムの障害について](https://www.zengin-net.jp/announcement/pdf/announcement_20231201.pdf) | Zengin-Net / NTT DATA | 2023-12-01 | A |
| [4] | [全銀システム障害に係る改善・再発防止策の進捗状況について](https://www.zengin-net.jp/announcement/pdf/announcement_20241010.pdf) | Zengin-Net | 2024-10-10 | A |
| [5] | [次期全銀システム基本方針](https://www.zengin-net.jp/announcement/pdf/20230316_basicpolicy_8Z.pdf) | Zengin-Net | 2023-03 | A |
| [6] | [Zengin-Net有識者会議 事務局説明資料](https://www.zengin-net.jp/zengin_net/pdf/250110_paper2.pdf) | Zengin-Net | 2025-01-10 | A |
| [7] | [日銀ネット等における ISO20022 に関する取り組み](https://www5.boj.or.jp/bojnet/iso20022/iso260612-01.htm) | Bank of Japan | — | A |
| [8] | [日銀ネットの運営](https://www.boj.or.jp/paym/bojnet/index.htm) | Bank of Japan | — | A |
| [9] | [外国送金の ISO20022 移行について](https://www.bk.mufg.jp/houjin/kokusai_gaitame/iso20022_ikou/index.html) | MUFG Bank | 2026-02 (as of) | A |
| [10] | [外国送金のお受け取り方法に関するお知らせ](https://www.bk.mufg.jp/info/20260116_gaikokusoukin_uketori.html) | MUFG Bank | 2026-01-16 | A |
| [11] | [MUFG Bankの ISO20022 対応を支援](https://www.biprogy.com/pdf/news/nr_251030.pdf) | BIPROGY | 2025-10-30 | C |

### Asia-Pacific

| # | Source | Publisher | Date | Confidence |
| --- | --- | --- | --- | --- |
| [12] | [MAS Electronic Payment System (MEPS+)](https://www.mas.gov.sg/regulation/payments/meps) | MAS | — | A |
| [13] | [ISO-20022 Adoption Study for The Monetary Authority of Singapore](https://www.mas.gov.sg/-/media/MAS/Singapore-Financial-Centre/Why-Singapore/MEPS/References/MAS-SWIFT-ISO-20022-Adoption-Study_20210624.pdf) | MAS・Swift | 2021-06-24 | A |
| [14] | [โครงการ BAHTNET ISO 20022](https://www.bot.or.th/th/our-services/financial-service/Member-BOT/Member-Corner/BAHTNET-ISO-20022.html) | Bank of Thailand | — | A |
| [15] | [Notification No. SorRorKhor. 8/2565 (BAHTNET ISO 20022 messages)](https://www.bot.or.th/content/dam/bot/documents/en/our-roles/payment-systems/payment-systems-notification---circulars/bahtnet-system/notification/19_SorRorKhor_8-2565_MessageWithISO20022.pdf) | Bank of Thailand | 2022-07-04 | A |
| [16] | [RBI Governor launches new ISO 20022 compliant RTGS System](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=29805) | Reserve Bank of India | 2013-10-19 | A |
| [17] | [ISO 20022 Migration for the Australian Payments System – Conclusions Paper](https://www.rba.gov.au/publications/consultations/202002-iso-20022-migration-for-the-australian-payments-system/pdf/iso-20022-migration-for-the-australian-payments-system-conclusions-paper.pdf) | RBA | 2020-02 | A |
| [18] | [AusPayNet's High Value Clearing System successfully migrates to ISO 20022 message standard](https://auspaynet.com.au/insights/Media-Release/HVCS20022) | AusPayNet | 2023-03-20 | A |
| [19] | [One year on: ISO 20022 in High Value Payments](https://auspaynet.com.au/insights/blog/OneYear20022) | AusPayNet | 2024-03-20 | A |
| [20] | [Migration Monitor 13 (Q3/4 2024)](https://auspaynet.com.au/sites/default/files/2024-12/Migration_Monitor_13_Q4_2024_2.pdf) | AusPayNet | 2024-12 | A |
| [21] | [Decommissioning of the BECS: RBA Risk Assessment Update](https://www.rba.gov.au/payments-and-infrastructure/new-payments-platform/bulk-electronic-clearing-system/decommissioning-of-the-becs-rba-risk-assessment-03-2026/pdf/becs-decommissioning-risk-assessment-03-2026.pdf) | RBA | 2026-03 | A |
| [22] | [The New Payments Platform](https://www.rba.gov.au/payments-and-infrastructure/new-payments-platform/about-npp.html) | RBA | — | A |

### US, Europe, Canada and Switzerland

| # | Source | Publisher | Date | Confidence |
| --- | --- | --- | --- | --- |
| [23] | [Fedwire Funds Service ISO 20022 Implementation Center](https://www.frbservices.org/resources/financial-services/wires/fedwire-funds-service-iso-20022-implementation-center/) | Federal Reserve Financial Services | 2026-08 (as of) | A |
| [24] | [New Message Format for the Fedwire Funds Service (Docket No. OP-1613)](https://public-inspection.federalregister.gov/2022-23002.pdf) | Federal Reserve Board | 2022-10-24 | A |
| [25] | [Federal Reserve Financial Services completes ISO 20022 migration for Fedwire Funds Service](https://www.frbservices.org/news/press-releases/071525-iso20022-migration-announcement/) | Federal Reserve Financial Services | 2025-07-15 | A |
| [26] | [Fedwire Funds Service ISO 20022 Frequently Asked Questions](https://www.frbservices.org/resources/financial-services/wires/fedwire-services-frequently-asked-questions/fedwire-service-iso-20022-faq/) | Federal Reserve Financial Services | — | A |
| [27] | [ISO 20022 Implementation Rescheduled to July 14](https://sfe.org/aws/SFE/pt/sd/news_article/585421/_PARENT/layout_details/false) | SFE | 2025-02-18 | B |
| [28] | [Eurosystem reschedules start of renewed wholesale payment system](https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html) | ECB | 2022-10-20 | A |
| [29] | [Successful launch of new T2 wholesale payment system](https://www.bancaditalia.it/media/bce-comunicati/documenti/2023/pr_Eurosystem_launches_new_RTGS_21032023.pdf) | ECB (hosted by Banca d'Italia) | 2023-03-21 | A |
| [30] | [TARGET Annual Report 2023](https://www.ecb.europa.eu/pub/pdf/targetar/ecb.targetar2023.en.pdf) | ECB | 2024 | A |
| [31] | [TARGET Services incident of 27th February 2025 – Post-mortem Report](https://www.ecb.europa.eu/press/intro/publications/pdf/ecb.miptopical251107.en.pdf) | ECB | 2025-11 | A |
| [32] | [TARGET Services Annual Report 2025](https://www.ecb.europa.eu/press/targetservar/html/ecb.targetservar2025.en.html) | ECB | 2026 | A |
| [33] | [RTGS Renewal Programme](https://www.bankofengland.co.uk/payments/rtgs-renewal-programme) | Bank of England | — | A |
| [34] | [ISO 20022: Implementing the global payments messaging standard within CHAPS and RTGS](https://www.bankofengland.co.uk/payments/rtgs-renewal-programme/iso-20022) | Bank of England | — | A |
| [35] | [ISO 20022 Handbook](https://www.bankofengland.co.uk/payments/rtgs-renewal-programme/iso-20022-handbook) | Bank of England | — | A |
| [36] | [MoU for the handling of temporary data truncation issues during the CHAPS ISO 20022 migration](https://www.bankofengland.co.uk/-/media/boe/files/memoranda-of-understanding/mou-for-the-handling-of-temporary-data-truncation-issues-during-the-chaps-iso-20022-migration.pdf) | Bank of England | 2022-05-03 | A |
| [37] | [Bank of England's Real-Time Gross Settlement System Renewal Programme](https://www.nao.org.uk/reports/bank-of-englands-real-time-gross-settlement-system-renewal-programme/) | National Audit Office (UK) | 2025-12 | A |
| [38] | [Bank of England and Accenture Announce Renewal of the Real-Time Gross Settlement Service](https://newsroom.accenture.com/news/2025/bank-of-england-and-accenture-announce-renewal-of-the-real-time-gross-settlement-service) | Accenture | 2025-09-01 | C |
| [39] | [Payments Canada launches Lynx, Canada's new high-value payment system](https://www.newswire.ca/news-releases/payments-canada-launches-lynx-canada-s-new-high-value-payment-system-843373808.html) | Payments Canada | 2021-09-01 | A |
| [40] | [Update on implementation timing of Lynx Release Two](https://www.payments.ca/update-implementation-timing-lynx-release-two) | Payments Canada | 2022-11-02 | A |
| [41] | [Lynx fully adopts the ISO 20022 standard](https://www.payments.ca/bringing-data-rich-high-value-payments-canada-lynx-fully-adopts-iso-20022-standard) | Payments Canada | 2026-01-14 | A |
| [42] | [Canada's Real-Time Rail program resumes with renewed momentum](https://www.payments.ca/canadas-real-time-rail-program-resumes-renewed-momentum) | Payments Canada | 2024-04-16 | A |
| [43] | [Canada's Real-Time Rail Quarterly Update: 2026 Q3](https://www.payments.ca/canadas-real-time-rail-quarterly-update-jude-pinto-2026-q3) | Payments Canada | 2026-07-09 | A |
| [44] | [The Swiss Interbank Clearing (SIC) payment system – Disclosure 2024](https://www.snb.ch/public/asset/en/www-snb-ch/publications/sicsystem-disclosure/sicsystem-disclosure-all/sicsystem_disclosure_2024/publications0_en/sicsystem_disclosure_2024.en.pdf) | SNB・SIX | 2025-09 | A |
| [45] | [New Generation of Swiss Payment System Enables Instant Payment](https://www.six-group.com/en/newsroom/media-releases/2024/20240116-six-instant-payment.html) | SIX | 2024-01-16 | A |
| [46] | [Market Launch of Instant Payments in Switzerland](https://www.six-group.com/en/newsroom/media-releases/2024/20240821-instant-payment-six-snb.html) | SIX | 2024-08-21 | A |
| [47] | [ISO 20022 – Swiss Payment Standards](https://www.six-group.com/en/products-services/banking-services/payment-standardization/standards/iso-20022.html) | SIX | — | A |
| [48] | [Current inpayment slips to be withdrawn from the market by 30 September 2022](https://www.six-group.com/dam/download/banking-services/billing-and-payments/qr-bill/point-de-presse/medienmitteilung-enddatum-esr-19012021-postfinance-six-final-en.pdf) | PostFinance・SIX | 2021-01-19 | A |
| [49] | [SIC Platform Release Notes Release 2026](https://www.six-group.com/dam/download/banking-services/standardization/sic-eurosic/5-3/sic-platform-releasenotes-2026-en.pdf) | SIX | 2026-09-21 | A |

### Global, industry, consortia and banks

| # | Source | Publisher | Date | Confidence |
| --- | --- | --- | --- | --- |
| [50] | [Global financial community completes switch to ISO 20022 (archived)](https://web.archive.org/web/20260829153136/https://www.swift.com/news-events/press-releases/global-financial-community-completes-switch-iso-20022-paving-way-new-levels-cross-border-payment-speed-and-innovation-around-world) | Swift | 2025-11-25 | A |
| [51] | [Swift accepts community request to start ISO 20022 migration in March 2023 (archived)](https://web.archive.org/web/20250207043035/https://www.swift.com/news-events/news/swift-accepts-community-request-start-iso-20022-migration-march-2023) | Swift | 2022-10 | A |
| [52] | [ISO 20022 FAQ: ISO 20022 to MT Translation (archived)](https://web.archive.org/web/2026/https://www.swift.com/standards/iso-20022/iso-20022-faqs/translation-services) | Swift | 2026 (as of) | A |
| [53] | [ISO 20022 FAQ: The removal of unstructured address (archived)](https://web.archive.org/web/2026/https://www.swift.com/standards/iso-20022/iso-20022-faqs/iso-20022-removal-unstructured-address) | Swift | 2026 (as of) | A |
| [54] | [Transaction Manager: supporting adoption of ISO 20022 (archived)](https://web.archive.org/web/2026/https://www.swift.com/news-events/news/transaction-manager-supporting-adoption-iso-20022-and-future-global-payments) | Swift | — | A |
| [55] | [Nordic banks take the first step to build world's first real-time, cross-border payment system](https://news.cision.com/p27-nordic-payments-platform/r/nordic-banks-take-the-first-step-to-build-world-s-first-real-time--cross-border-payment-system-in-mu,c2941821) | P27 | 2019-10-08 | A |
| [56] | [Mastercard and P27 Nordic Payments Platform to build a world first real-time payments system](https://news.cision.com/p27-nordic-payments-platform/r/mastercard-and-p27-nordic-payments-platform-to-build-a-world-first-real-time-payments-system-across-,c3211811) | P27 | 2019-06-25 | A |
| [57] | [P27 has withdrawn its clearing license application](https://news.cision.com/p27-nordic-payments-platform/r/p27-has-withdrawn-its-clearing-license-application,c3750183) | P27 | 2023-04-20 | A |
| [58] | [P27 starts new joint project with Bankgirot… (archived)](https://web.archive.org/web/20230724190020/https://nordicpayments.eu/p27-starts-new-joint-project-with-bankgirot-focusing-on-swedish-payment-infrastructure-and-closes-down-operations-in-finland-and-denmark/) | P27 | 2023-05-24 | A |
| [59] | [P27 to close operations – remains as owner of Bankgirot (archived)](https://web.archive.org/web/20231111220306/https://nordicpayments.eu/p27-to-close-operations-remains-as-owner-of-bankgirot/) | P27 | 2023-09-28 | A |
| [60] | [NatWest adopts low code approach for Payments Modernisation](https://www.natwestgroup.com/news-and-insights/news-room/press-releases/enterprise/2023/sep/natwest-adopts-low-code-approach-for-payments-modernisation.html) | NatWest Group | 2023-09-05 | A |
| [61] | [How NatWest is modernising payments with IPF](https://iconsolutions.com/case-studies/how-natwest-is-modernising-payments-with-ipf) | Icon Solutions | 2025-04-07 | C |

### Supplementary cases

| # | Source | Publisher | Date | Confidence |
| --- | --- | --- | --- | --- |
| [62] | [SEPA: Commission introduces an additional transition period of six months (IP/14/6)](https://ec.europa.eu/commission/presscorner/api/documents?reference=IP/14/6&language=en) | European Commission | 2014-01-09 | A |
| [63] | [ECB publishes second SEPA migration report](https://www.ecb.europa.eu/press/pr/date/2013/html/pr131024.en.html) | ECB | 2013-10-24 | A |
| [64] | [SEPA reaches major milestone for retail payments](https://www.ecb.europa.eu/press/pr/date/2014/html/pr140801.en.html) | ECB | 2014-08-01 | A |
| [65] | [Interbank Infrastructure Renewal (IIR)](https://www.psr.org.uk/our-work/interbank-infrastructure-renewal-iir/) | Payment Systems Regulator | 2025-10 (updated) | A |
| [66] | [PSR sets out decisions for reducing risks to the successful renewal of the UK's interbank payments infrastructure](https://www.psr.org.uk/news-and-updates/latest-news/news/payment-systems-regulator-sets-out-decisions-for-reducing-risks-to-the-successful-renewal-of-the-uk-s-interbank-payments-infrastructure/) | Payment Systems Regulator | 2021-07-29 | A |
| [67] | [National Payments Vision](https://www.gov.uk/government/publications/national-payments-vision) | HM Treasury | 2024-11 | A |
| [68] | [Payments Vision Delivery Committee update](https://www.gov.uk/government/publications/national-payments-vision/payments-vision-delivery-committee-update) | HM Treasury | 2025-07-15 | A |
| [69] | [Pay.UK and Vocalink extend contracts](https://www.wearepay.uk/pay-uk-and-vocalink-extend-contracts/) | Pay.UK | 2025-12 | A |
| [70] | [ISO 20022 Upgrade of SWIFT Messages for Money Settlement](https://www.hkex.com.hk/Services/Clearing/Securities/What_s-New/ISO-20022-Upgrade-of-SWIFT-Messages-for-Money-Settlement?sc_lang=en) | HKEX (CHATS participant notice) | 2024 | B |
| [71] | [BI Launches Bank Indonesia Fast Payment](https://www.bi.go.id/en/publikasi/ruang-media/news-release/Pages/sp_2333421.aspx) | Bank Indonesia | 2021-12-21 | A |
| [72] | [RENTAS Modernisation – Focused Strategy Paper](https://www.bnm.gov.my/documents/20124/943361/RENTAS_Modernisation_Strategy_Paper.pdf) | Bank Negara Malaysia | 2024-12-20 | A |
| [73] | [Initiatives to Further Improve BOK-Wire+](https://www.bok.or.kr/eng/main/contents.do?menuNo=400412) | Bank of Korea | — | A |
| [74] | [Lynx: Canada's new high-value payment system](https://www.payments.ca/lynx-canadas-new-high-value-payment-system) | Payments Canada | 2022-10-11 | A |
