# Q09 Testing methods, LLM evaluation and readiness evidence

English | [日本語](./Q09_testing_and_llm_evaluation.ja.md)

**Question:** what does published work say about comparing test methods, letting a language model choose tests or judge them, and deciding that many parties are ready? Where does it agree with our results, and where does it not?

**Conclusion:** the literature supports the way the comparison was built: a random baseline, equal numbers of tests, a rule fixed in advance and verdicts from rules. It does not support a general claim that AI tests better or worse. Published results point both ways, and our comparison uses fewer repetitions than the guidelines ask for.

**Status:** as of 2026-12-31. Our own results are in the [evidence index](../evidence/README.md), and the decision about the model is in [ADR-I03](../adr/ADR-I03_domestic-regional-models-and-hybrid-adaptive-tests.md).

## Sources and verification scope

Every source below was opened on 2026-12-31, and the passages used here were compared with the text. That covers the cited passages, not every page. This is a targeted reading, not a systematic review: nobody searched databases with a fixed protocol, and important work may be missing.

| ID | Primary source | What it reports | What it does not show |
| --- | --- | --- | --- |
| Q09-S001 | A. Arcuri, L. Briand, [Adaptive Random Testing: An Illusion of Effectiveness](https://doi.org/10.1145/2001420.2001452), ISSTA 2011 ([author copy](https://cms.simula.no/sites/default/files/publications/Simula.approve.48.pdf)) | 3,727 mutated programs. With a small, fixed number of tests, the refined method does only slightly better than random testing, and it is very inefficient once its own computation is counted | Anything about language models |
| Q09-S002 | A. Arcuri, L. Briand, [A Hitchhiker's Guide to Statistical Tests for Assessing Randomized Algorithms in Software Engineering](https://cms.simula.no/sites/default/files/publications/Simula.simula.670.pdf), Simula report 2011-13; later in STVR 24(3), 2014 | Report effect sizes and confidence intervals, not only p-values. Run each algorithm 1,000 times per artifact if possible. If time is short, use at least 10 runs and more artifacts | Which test fits paired defects with few repetitions |
| Q09-S003 | G. Klees et al., [Evaluating Fuzz Testing](https://arxiv.org/abs/1808.09700), CCS 2018 | All 32 papers examined had problems in their evaluation. The authors ran at least 30 trials per configuration. The leading tool can change during a run, so short runs can mislead | That a change of leader happens at the same point elsewhere |
| Q09-S004 | M. Schäfer et al., [An Empirical Evaluation of Using Large Language Models for Automated Unit Test Generation](https://arxiv.org/abs/2302.06527), IEEE TSE 2024 | On 25 npm packages, tests from GPT-3.5-turbo reached a median statement coverage of 70.2%, against 51.3% for a feedback-directed tool. Another model did somewhat worse | Detection of real faults |
| Q09-S005 | N. Alshahwan et al., [Automated Unit Test Improvement using Large Language Models at Meta](https://arxiv.org/abs/2402.09171), FSE 2024 | In one evaluation, 75% of the generated tests built, 57% passed reliably and 25% raised coverage. Automatic filters discard the rest | A comparison with random choice |
| Q09-S006 | C. Foster et al., [Mutation-Guided LLM-based Test Generation at Meta](https://arxiv.org/abs/2501.12862), FSE 2025 | 571 tests from 10,795 classes. Engineers accepted 73% of the tests that they reviewed. 277 tests would have been lost if only line coverage had counted | A controlled comparison with a baseline |
| Q09-S007 | G. Wang et al., [Mutation-Guided Unit Test Generation with a Large Language Model](https://arxiv.org/abs/2506.02954), preprint v5, 2025 | On two sets of small Java programs, mutation scores of 89.5% and 89.1%, against 69.5% and 58.9% for the search-based tool EvoSuite. On one set, EvoSuite had the higher coverage | Equal numbers of tests, or larger systems |
| Q09-S008 | A. Abdullin et al., [Test Wars](https://arxiv.org/abs/2501.10200), preprint, 2025 | On 136 real Java bugs with 10 runs per tool, an LLM tool with GPT-4o reproduced none. EvoSuite reproduced 5.88% and the symbolic tool Kex 7.35%. The LLM tool also had lower coverage, but better mutation scores | That later models or other tasks behave the same way |
| Q09-S009 | E. T. Barr et al., [The Oracle Problem in Software Testing: A Survey](https://doi.org/10.1109/TSE.2014.2372785), IEEE TSE 41(5), 2015 | Telling correct behaviour from incorrect behaviour is a problem of its own and limits how far testing can be automated | That a given set of rules is complete |
| Q09-S010 | L. Zheng et al., [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685), NeurIPS 2023 | Strong models agree with people in over 80% of cases when they compare chat answers. They also show position, verbosity and other biases | Verdicts on software output |
| Q09-S011 | S. Ouyang et al., [An Empirical Study of the Non-determinism of ChatGPT in Code Generation](https://arxiv.org/abs/2308.02828), ACM TOSEM 2025 | 829 problems. With default settings, the share of tasks in which no two answers gave the same test output was 47.56% to 75.76%, depending on the dataset. A temperature of 0 reduces the variation but does not remove it | The variation of current models |
| Q09-S012 | R. Just et al., [Are Mutants a Valid Substitute for Real Faults in Software Testing?](https://doi.org/10.1145/2635868.2635929), FSE 2014 ([author copy](https://www.cs.ubc.ca/~rtholmes/papers/fse_2014_just.pdf)) | 357 real faults in five Java programs. For 73% of them, artificial errors were a useful stand-in. For 27%, they were not | That our generated defects resemble real ones |
| Q09-S013 | M. Papadakis et al., [Are Mutation Scores Correlated with Real Fault Detection?](https://doi.org/10.1145/3180155.3180183), ICSE 2018 ([author copy](https://mpapad.github.io/publications/pdfs/ICSE2018.pdf)) | The correlation is weak once the size of the test suite is held constant | That artificial errors are useless |
| Q09-S014 | FCA, [Final Notice: TSB Bank plc](https://www.fca.org.uk/publication/final-notices/tsb-bank-plc-2022.pdf), 20 December 2022 | Paragraphs 4.200 to 4.205: performance was tested in one of two data centres. The final test report said so, but neither it nor its two-page summary named the risk. The departments that signed off were unaware of it, and a change in who confirmed the tests was not clearly brought to the board | That better evidence alone would have prevented the outage |
| Q09-S015 | Zengin-Net, NTT DATA, [Report on the Zengin System incident](https://www.zengin-net.jp/announcement/pdf/announcement_20231201.pdf) (in Japanese), 1 December 2023 | 14 institutions moved to new connection equipment, and the equipment of 10 failed. Tables that had not been changed on purpose were not checked directly, and the tests did not vary enough to resemble production | That another test method would have found it |
| Q09-S016 | ECB, [Eurosystem reschedules start of renewed wholesale payment system](https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr221020~432ea01228.en.html), 20 October 2022 | The start moved from November 2022 to March 2023 to give users more time to complete their tests in a stable environment | Which test method was missing |

## What the sources say about our comparison

Our figures come from [EV-HOLDOUT](../evidence/azure/EV-HOLDOUT.20261231.json) and [EV-ANALYSIS](../evidence/local/EV-ANALYSIS.json).

| Point | Sources | Our result | Agreement |
| --- | --- | --- | --- |
| Random choice is a serious opponent | S001 | With about 60 tests, random choice finds 89% of 20 defects | Agrees. Without this baseline, 95% for the agent would look like a large success |
| The leader can change with the budget | S003 | Up to 33 extra tests, random choice is level or ahead for almost the whole course. From 34 on, the agent stays ahead | Agrees. One number at one budget would hide this |
| The model matters | S004 | 95% with one model and 8% with another on the same defects | Agrees in direction. The size of our gap is specific to this task |
| Report the effect and its uncertainty | S002 | Lead of 5.7 points, 95% interval 0.7 to 10.8 | Followed, but the interval was computed after the runs |
| Repeat often enough | S002, S003 | 3 runs per defect on 20 defects | **Not met.** The guide asks for at least 10 runs per artifact, and the fuzzing study used 30 |
| LLM tests against established tools | S004, S007 favourable; S008 mixed: worse on coverage and real bugs, better on mutation scores | Ahead of tests from the specification, not shown to be ahead of random choice | Mixed, like the literature. The tasks and measures differ, so none of these results confirms or refutes ours |
| Artificial defects stand in for real ones | S012, S013 | All 20 defects were generated by a tool that the author wrote | Unknown. Equal numbers of tests remove one known distortion, but not this one |

## What the sources say about the design

- **Keep verdicts away from the model.** S009 explains why the verdict is a separate problem. S010 and S011 show that a model can be biased as a judge and can answer differently on each run. They do not show that a model is always a poor judge: S010 reports agreement above 80% on chat answers. For a verdict that an auditor has to repeat, a rule is the safer choice where a rule can be written.
- **Carry the limits of a test up to the decision.** S014 describes this failure in a real migration: the report mentioned the limited test, the summary did not name the risk, and the people who signed did not know. Our own failure of 12 December was of the same kind. An unfinished run was missing from the summary, and the approval went through ([validation](../validation.md#second-round-2026-12-12)). The scale and the consequences are not comparable.
- **Check what was not changed.** S015 supports the requirement to test unchanged dependencies.
- **Make waiting possible.** S016 shows an organisation that moved a date because users had not finished testing. A status such as Unknown is meant to make that visible earlier. We have not shown that it would.

## Azure components

These Microsoft Learn pages were opened on 2026-12-31. They describe the products. They do not show that a deployment uses them correctly; for that, see the [evidence index](../evidence/README.md).

| ID | Page | Statement used |
| --- | --- | --- |
| Q09-V01 | [Jobs in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/jobs) | Jobs can start from events and retry a failed replica up to a set limit. This is not a promise that work runs exactly once |
| Q09-V02 | [Managed identities in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity) | An app can use its own identity without stored credentials. The permissions still have to be right |
| Q09-V03 | [Restore a database from a backup](https://learn.microsoft.com/en-us/azure/azure-sql/database/recovery-using-backups?view=azuresql) | A restore creates a new database and cannot overwrite an existing one |
| Q09-V04 | [What is a private endpoint?](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-overview) | A private endpoint does not by itself close public access. That has to be switched off separately |
| Q09-V05 | [Deployment types for Foundry Models](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types) | Data Zone processing stays within the US, the EU or Asia Pacific. The Asia Pacific zone covers several regions, not one country |
| Q09-V06 | [Azure Policy: deny effect](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-deny) | A matching create or update request is refused with 403. Existing resources are only marked as non-compliant |

## What is still unknown

- Whether the result holds with 10 or more runs per defect, other types of defect, or defects from a real migration.
- Whether any published study compares an LLM agent with random choice at equal numbers of tests on message conversion. This reading found none.
- How much of the agent's result depends on the prompts and on the typed list of tests that the author wrote.
