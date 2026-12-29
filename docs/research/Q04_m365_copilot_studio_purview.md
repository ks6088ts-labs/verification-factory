# Q04 Low-code, approvals and document retention

English | [日本語](./Q04_m365_copilot_studio_purview.ja.md)

**Question:** should Microsoft 365, Copilot Studio, Teams or Purview be part of the MVP, and which system should hold the authoritative record of a human decision?

**Conclusion:** none of these products is mandatory for the MVP. The MVP records decisions in one place, a lightweight web UI backed by central SQL. Add a product only after checking where each feature processes data and which system stays authoritative for human decisions.

**Status:** as of 2026-11-02. Shared status and limitations: [documentation index](../README.md#terminology-and-limitations).

## Sources and verification scope

The first three sources were read on 2026-11-02. The two Purview pages are old research references and were not rechecked.

| ID | Primary source | Verified scope |
| --- | --- | --- |
| Q04-S001 | [Power Platform generative-AI locations](https://learn.microsoft.com/en-us/power-platform/admin/geographical-availability-copilot) | 2026-11-02. Conditions vary with data movement between regions, capacity and feature. For Japanese environments, the table lists Azure OpenAI hosting in the US |
| Q04-S007 | [Teams Approvals administration](https://learn.microsoft.com/en-us/microsoftteams/approval-admin) | 2026-11-02. Approvals are stored in the default Dataverse, and responses to templates are also stored in Forms. Check restoration and retention at adoption |
| Q04-V01 | [Pipelines approvals/checks](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops) | 2026-11-02. A resource administrator can disable or bypass checks. The person who did so is recorded |
| Q04-S009 | [Purview Audit](https://learn.microsoft.com/en-us/purview/audit-solutions-overview) | Old research reference. Retention, coverage and licensing not rechecked |
| Q04-S010 | [Records management](https://learn.microsoft.com/en-us/purview/records-management) | Old research reference. Check the settings for regulatory records and others, and the retention and deletion conditions, at adoption |

Three old price references remain. Their unit prices were not retrieved again this time:

- Q04-S004: [Copilot Studio pricing](https://www.microsoft.com/en-us/microsoft-365-copilot/pricing/copilot-studio)
- Q04-S005: [Retail Prices API](https://prices.azure.com/api/retail/prices)
- Q04-S006: [Agent 365](https://www.microsoft.com/en-us/microsoft-agent-365)

They were inputs to the old calculation in Q08 and must not be read as a current estimate.

## Decisions

The deciding factor is to have a single authority for each decision. If two systems can both approve, they can disagree.

| Choice | Current proposal | Reasons and constraints |
| --- | --- | --- |
| MVP approval | Lightweight web UI and central SQL | One authority covers the target version, expiry, separation of duties and revocation |
| Integration with real operations | The IT service management system (ITSM) is the authority. Pipelines acts as a verification gate | Do not let both decide independently. Test outages, old versions and administrator exceptions |
| Teams | A future channel for notifications and an entry point | Carry no confidential information. Show a failed notification as undelivered |
| Copilot Studio | Conditional alternative | It can be integrated with an external verification platform. The suitability of its planner, connected models, connectors and records must be checked |
| SharePoint and Purview | Add if retention or publication work requires them | Do not copy bank details to the centre. A label does not prove that content is valid or that an audit accepted it |

Three common claims are too strong:

- “All generative AI stops unless overseas movement is enabled.”
- “Low-code cannot implement tests.”
- “Checks cannot be removed.”

Decide from the specific settings, features, permissions and connections instead.

## What is still unknown

- **Processing in the country.** Data storage in M365 and domestic inference are separate conditions. The years in which older material said features were planned for Japan must not decide whether to adopt them now. Connecting a domestic model does not show that orchestration is domestic too. Check each contract and feature.
- **Purview coverage.** Two generalizations are withdrawn: that all Foundry data is outside Purview, and that every prompt is stored in a mailbox. Identify the channel, integration and storage settings that are actually used.

Related: [ADR-E07](../adr/ADR-E07_single-decision-authority.md), [PRD](../prd.md).
