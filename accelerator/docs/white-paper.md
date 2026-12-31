# Before you add tests, find out why the pass count misleads you

*Three checks for migration tests, and an approval that should have been refused*

English | [日本語](./white-paper.ja.md)

**Read this first**

- **Author and version.** ks6088ts, version of 31 December 2026. No independent expert has reviewed it.
- **Data.** All data is made up. The banks, companies and payment rules in it do not exist.
- **Built and run.** Three examples ran on my own machine. One of them, the payments example, also ran on Azure in the Japan East region. **Design only:** recovery from the loss of a zone or a region.
- **Numbers.** Every result that I report about my systems is a measurement, not an estimate or a target. I measured on my machine on 25 November, 27 December and 28 December 2026, and on Azure between 2 November and 27 December 2026. On 31 December, I compared five AI models from my machine, with only the models on Azure, and then measured again inside an Azure environment. The intervals in section 6 are calculated from those records. [Appendix B](#appendix-b-measurements) lists the records.
- **Readers.** This paper is for people who decide whether a migration is ready, and for architects who design its tests. You do not need to know anything about payments.

## 1. Abstract

On 12 December 2026, a fictional bank's new payment system passed [200 of 200 required tests](../evidence/case-study/EV-CLOUD-E2E-FIRST.20261212.json) on Azure. But the run had stopped before it finished. The bank was still shown as ready, and the approval was accepted.

**My claim is this. Before you add tests, find out whether the pass count misleads you through a wrong expectation, a missing case or an unfinished run, because more tests fix only the second.**

Microsoft's guidance already covers each part: check your own tests, cover the edge cases, and stop a release when a check fails. In the guides that I read, I found no way to tell the three problems apart. I also found no statement of who has to act on each.

The strongest evidence comes from changing one thing at a time. With the wrong settings, [8 of 12 tests](./verification.md#4-judge-every-participant-with-its-own-settings) failed on a correct system. All my tests together still missed some small errors that a tool had put into a correct program. Only [4 of those 28](#appendix-e-the-28-missed-errors) needed another test. I then added the outcome of the run to the summary. In two later rounds, a run did not finish again, and the server refused the approval both times.

The biggest limitation is that I made the systems, the defects, the tests and the data myself. Only the third problem happened by accident. The results show how the checks work, not how often you will need them.

Next week, take one recorded test run. Judge it with the right settings and with the wrong ones. Then stop one run early, and follow it until the server refuses the approval.

## 2. Every required test passed, the run did not finish, and the approval went through

The case study is a fictional group of regional banks. They share one payment system, and it has to move to a new message format. Each bank tests the new system in its own environment. Only a signed summary of the tests leaves the bank. A shared service reads the summaries and shows each bank as *Ready*, *NotReady* or *Unknown*. A board then approves the move.

I had a rule for missing evidence: the state must be Unknown, never Ready. The rule was correct, and it had passed its own tests.

On 12 December 2026, I ran the whole process on Azure. This is what [the record](../evidence/case-study/EV-CLOUD-E2E-FIRST.20261212.json) shows:

1. One bank's repaired system passed all 200 required tests.
2. An AI agent looked for further problems. It used up its limit and stopped.
3. The run was correctly recorded as *Incomplete*.
4. The bank was shown as *Ready*.
5. The approval was accepted.

![Two rows. In the first run on 12 December, the run did not finish, the signed summary did not say so, the bank was shown as Ready and the approval was accepted. After the fix, the run did not finish, the summary said so, the bank was shown as Unknown and the approval was refused.](./figures/lost-status.svg)

*Figure 1. The information was lost between the run and the signed summary.*

**Where it was lost.** The summary held the test counts, the result of a recovery drill and a review. It did not say whether the run had finished. To the rule, nothing was missing. **A rule can notice missing evidence only if someone has told it to require that evidence.**

**What "Incomplete" means here.** A run is Incomplete when the required tests or the drill give no clear result, or when the evidence cannot be verified. It is also Incomplete when an AI stage hits a limit, fails or has no model to use.

**What I fixed at once.** The summary now includes the outcome of the run. Unless that outcome is *Passed* or *Failed*, the bank is Unknown. The larger mistake was in my first design. I had checked each part, but I had not checked whether the outcome of a run reached the approval.

**What this event does not show.** It is one event in one system, so it does not say how often this happens. One account played every role, and one approval was enough. The record is marked as failed, for two reasons. My test script expected every run to finish. It also could not read the reason given for an earlier, correct refusal. The script noticed the unfinished run. The system itself did not.

## 3. Change one thing at a time to see which problem you have

**Before you add tests, find out whether the pass count misleads you through a wrong expectation, a missing case or an unfinished run, because more tests fix only the second.**

For each problem, change one thing and keep everything else the same. If the result changes, you know where to look. You need recorded output and a small script, not a special tool. By "more tests", I mean more tests of the new system. The third check is a test too, but it tests the path to the approval.

| What is wrong | Change only this | What you learn | What it cannot tell you | Who acts |
| --- | --- | --- | --- | --- |
| **1. Wrong expectation** | The settings used to judge. Keep the recorded output of a version that you trust | If the result changes, the right answer depends on the settings. A report that does not name them cannot be trusted | Whether the settings themselves are right | The test lead |
| **2. Missing case** | The input. Try each limit, and the values just inside and outside it | If only the new version fails, it has a defect. If the trusted version fails too, it is also wrong, or nobody has decided what is right | Whether you have listed every limit | The owner of the new version, or the rule owner |
| **3. Unfinished run** | The status of the run. Mark it as unfinished and keep every result as a pass | If the approval is still accepted, the status was lost on the way | Whether your definition of "finished" is good enough | The person responsible for the release decision |

The *rule owner* is the person who may decide what correct output is.

**Keep this order.** With the wrong settings, the answers to the second check mean nothing. The third check does not depend on the other two. Do it before the first approval that matters.

**How I met them.** Only the third problem happened by accident. I caused the first one on purpose, and I planted the defects that revealed the second.

**What all three checks miss.** Suppose that the authors of the rules misunderstood the requirements, and the system contains the same misunderstanding. All three checks will look fine. Ask someone who did not write the rules to review them. The checks also do not cover tests that fail at random, or a broken test environment. There may be other causes that I did not meet.

## 4. Existing guidance covers the parts, but I found no way to tell them apart

The individual ideas are not new, and I do not claim to have invented them. On 28 December 2026, I searched Microsoft Learn and compared this paper with the guides that came closest. This was not a full review of earlier work.

| Existing guide | What it says | What this paper adds |
| --- | --- | --- |
| [Strategies for testing](https://learn.microsoft.com/azure/well-architected/operational-excellence/testing), Azure Well-Architected Framework | Validate your own tests. A failure should point to a problem in the application, not in the test | One change that shows a wrong expectation when each participant has a different right answer |
| [Mutation testing](https://learn.microsoft.com/dotnet/core/testing/mutation-testing), .NET | Put small errors into a program, and add tests for those that your tests miss. Do not chase a score of 100%. If you need a score, check separately that one was produced | Some missed errors need a decision, not a test. The last piece of advice is the third problem inside one tool. I follow it to the approval |
| [Deployment gates](https://learn.microsoft.com/azure/devops/pipelines/release/approvals/gates?view=azure-devops), Azure Pipelines | A release continues only if every gate that you set up succeeds in time | A gate cannot notice what nobody asked it to check. Stop a run on purpose to find that gap |
| [AI agent orchestration patterns](https://learn.microsoft.com/azure/architecture/ai-ml/guide/ai-agent-design-patterns), Azure Architecture Center | Limit an agent's work, decide what happens at the limit, and show errors instead of hiding them | A case where the limit worked and the status was recorded, but the approval still went through |
| [Migration preparation](https://learn.microsoft.com/azure/cloud-adoption-framework/migration/preparation-compatibility), Cloud Adoption Framework | Name the evidence that each readiness criterion requires | A way to keep "no evidence" apart from "passed" |

**Research on testing.** On 31 December, I read published work on comparing test methods and on AI in testing. I opened each source and checked the passages that I use. It was a targeted reading, not a systematic review. [Appendix I](#appendix-i-how-ai-was-used-and-references) lists the sources.

| Question | What was found | What it means here |
| --- | --- | --- |
| What should a test method be compared with? | With a small, fixed number of tests, a refined method did only slightly better than random testing (Arcuri and Briand, ISSTA 2011). The leader can change during a run (Klees et al., 2018) | I compare with random choice, give every method the same number of tests, and show the whole course |
| Do language models write good tests? | Results differ. Models did better than existing tools on code coverage (Schäfer et al., 2024) and on artificial errors (Wang et al., 2025). In another study, a model did better on artificial errors but worse on coverage, and reproduced none of 136 real bugs, where two older tools reproduced 5.88% and 7.35% (Abdullin et al., 2025) | I name the model and the conditions, and make no general claim |
| Can a language model judge? | Strong models agree with people in over 80% of comparisons of chat answers, but they are biased, for example by the order of the answers (Zheng et al., 2023). Repeated answers can differ (Ouyang et al., 2025) | Rules judge, because the verdict has to be repeatable |
| Can made-up errors stand in for real ones? | For 73% of 357 real errors, yes. For 27%, no (Just et al., 2014) | My results say nothing about real migrations |
| Does evidence reach the people who decide? | At the British bank TSB, performance was tested in one of two data centres. The final report said so, but neither it nor its summary named the risk, and the departments that signed off did not know (FCA, 2022) | This resembles the third problem, in a real and far larger migration. It does not show that my check would have helped |

What I add is the comparison itself: three problems that can look the same in a report, one change that separates each, and the person who has to act.

## 5. The same output passed or failed, depending on the settings used to judge it

**What happens.** Several participants use one system, each with its own settings. An answer that is right for one is wrong for another. If the tests use the default settings, they report defects that do not exist. Nothing in the count says that the test is the cause.

**Example.** An API returns the display name of a person. Some customer companies want the given name first, and others want the family name first. I took a correct version, set it to "family name first" and recorded its 12 responses. Then I judged the same recorded responses twice.

| Settings used to judge | The system returned | The test expected | Result |
| --- | --- | --- | --- |
| Family name first, which is right for this company | `Sato Hana` | `Sato Hana` | 12 of 12 pass |
| Given name first, the default | `Sato Hana` | `Hana Sato` | 8 fail, 4 pass |

The responses were identical. Only the settings changed. A team that saw only the second report would look for a defect in the system. "Fixing" it would break something that works. More tests with the same wrong settings would only add false alarms.

**How to check.** Take output that you have already recorded from a version you trust. Judge it with the participant's own settings, and then with those of another participant. If the two results are the same, your tests may not cover the settings at all. That is worth knowing too. If your expected values are fixed in the test code, find out whose settings they assume. You can [repeat my experiment](./verification.md#4-judge-every-participant-with-its-own-settings) without a cloud account. I repeated it on 28 December 2026 and got the same result.

**How to fix it.** Write the settings into every test report, next to the version of the rules. When you hand a report to another team, add the version of the system, the input and the recorded output. If nobody can say which settings were used, do not decide yet. A signature on a wrong report does not make it right.

**What this check does not show.** I chose the wrong settings on purpose. The experiment shows that the check works, not how often teams make this mistake. It also cannot tell you whether the recorded settings are what the participant really wants. Only the participant can confirm that.

## 6. More tests found more, but most of what they still missed needed a decision

**What happens.** Some defects appear only at a limit: the longest name, the largest order, a negative amount. My handwritten tests did not reach many of those limits.

**Example.** For the payments example, I listed the limits of every input field. A tool then created 85 tests at and around them. Four versions of the system each had a hidden defect. My 200 required tests found one of the four, and the generated tests found [all four](../evidence/case-study/EV-DERIVED.json).

To see what was still missed, a tool put small errors into a correct version, one at a time. This is called *mutation testing*. My required tests missed 47 of 110 errors. With the generated tests, they missed 31. With a further fixed set, they missed [28](../evidence/case-study/EV-MUTATION.json). I sorted those 28.

| Why the error was missed | Errors | What it needs |
| --- | ---: | --- |
| No valid input shows a difference | 11 | Nothing. Write down the reason |
| No rule covers that part of the output | 8 | A decision by the rule owner |
| The rules do not say what is correct | 5 | A decision by the rule owner |
| No test reaches that exact limit | 4 | Another test |

Leave out the first 11, and 17 remain. Of those, 13 needed a decision and 4 needed a test. Some errors share a cause. Counted as separate questions, there were 8 decisions and 2 limits to test ([full list](#appendix-e-the-28-missed-errors)).

**How to check.** Test each limit on the version that you trust first, and then on the new one. Sort every failure and every missed error before anyone writes a test.

**How to fix it.** Send the open questions to the rule owner. Add tests only for the last group.

**Can an AI agent choose the tests instead?** It can find many defects, but I could not show that it is better than chance. On 31 December, I compared five models in two comparisons, one from my machine and one as a job inside the Azure environment. Each used new defects, and every method got the same number of extra tests. I had set the rule before the runs: an agent has an advantage only if it leads every other method by at least 0.10.

| Model | Where, and which defects | Defects | Agent | Random choice | Generated tests | Lead over random choice (95% interval) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| gpt-6.3-astra | [My machine](../evidence/case-study/EV-HOLDOUT.20261231.json) | 20 | **0.95** | 0.893 | 0.371 | +0.057 (0.007 to 0.108) |
| gpt-6.3-astra | [Azure, all: the result that my rule counts](../evidence/case-study/EV-HOLDOUT.20261231-azure.json) | 40 | 0.52 | 0.496 | 0.336 | +0.024 (−0.015 to 0.063) |
| gpt-6.3-astra | Azure, no refused request | 22 | 0.882 | 0.822 | 0.541 | +0.059 (−0.002 to 0.118) |
| gpt-6.2-sol | Azure, no refused request | 19 | 0.779 | 0.796 | 0.632 | −0.017 (−0.087 to 0.049) |
| gpt-6-luna | Azure, no refused request | 40 | 0.52 | 0.737 | 0.477 | −0.217 (−0.287 to −0.152) |
| gpt-5.4-mini | Azure, no refused request | 35 | 0.32 | 0.623 | 0.371 | −0.303 (−0.369 to −0.237) |
| gpt-4.1-mini | Azure, no refused request | 40 | 0.085 | 0.268 | 0.114 | −0.183 (−0.233 to −0.134) |

"No refused request" leaves out the defects for which the model service refused a request. I chose that view after the run ([analysis](../evidence/case-study/EV-ANALYSIS-AZURE.json)), so it describes the result and does not decide it. These rows use different defects, so they do not compare the models with each other. Over all 40 defects, the other four models did not beat random choice either.

![Line chart of the share of defects found against the number of extra tests per run, from my machine. Random choice rises quickly and reaches 89% after 60 tests. gpt-6.3-astra stays below 20% until test 20, overtakes random choice at test 34 and reaches 95%. Generated tests reach 37%. gpt-4.1-mini stays at 8%.](./figures/detection-curve.svg)

*Figure 2. Defects found as the number of extra tests grows, on the 20 defects tested from my machine ([analysis](../evidence/case-study/EV-ANALYSIS.json)).*

![Line chart of the share of defects found on Azure against the number of extra tests. On the 22 defects without a refused request, the agent reaches 88% and random choice 82%. On all 40 defects, the agent reaches 52% and random choice 50%.](./figures/detection-curve-azure.svg)

*Figure 3. gpt-6.3-astra on Azure. Solid lines leave out the defects with a refused request.*

- **No advantage is shown, and the comparison had little room for one.** On my machine, random choice left only 0.107 to gain, and my rule asked for 0.10. A real but small lead, or defects that are too easy, would look the same.
- **The lead comes late and is worth about 23 tests.** After 24 tests, the agent had found 0.367 and random choice 0.642. The agent stayed ahead from test 34 on. Random choice needs 83 tests to find what the agent found with 60. My tests take a moment, so 23 more of them cost less than the USD 0.65 for one run of the agent. If your tests are slow or expensive, the answer may be different. I did not measure that.
- **The order of the tests probably explains the slow start.** The agent sends five plans of up to 12 tests. It cannot have learned from a failure, because the curve counts the first test that fails. On Azure, I looked at the defects that every model could test. Random choice finds those in the payment note and those in the address about equally fast. gpt-6.3-astra found the first kind at test 1 and the second at test 28.5 (medians). It seems to start with the note, while random choice covers every field from the start. With few tests, therefore, spread them. I worked this out after the runs, and I did not save the tests that the agent chose, so the order is inferred.
- **The choice of model matters most.** Ten of the defects on Azure could be tested by all five models without a refused request. On these, under the same conditions, gpt-6.3-astra found 0.90, gpt-6.2-sol 0.88, gpt-6-luna 0.72, gpt-5.4-mini 0.44 and gpt-4.1-mini 0.16. Random choice with 60 tests finds 0.887. The weaker models stopped earlier, but random choice found more with equally few tests, so their choices were weaker too. These data do not separate the first two, and the second costs about a quarter as much. I chose the ten defects after the run, and they are slightly easier than all 40, of which random choice finds 0.828.
- **The official Azure result mixes ability with availability.** For about 20 minutes, the model service refused about three quarters of the requests, and 83 of 200 runs stopped early. It processed about 21,000 tokens a minute then, of a quota of 200,000, and I do not know the cause ([record](../evidence/case-study/EV-THROTTLING.20261231-azure.json)). I prepared a repeat of the affected defects and stopped it before it gave a result.

**What the averages hide.** I looked at single defects after the run. There are few of them, so what follows is a set of ideas to test ([analysis](../evidence/case-study/EV-ANALYSIS-AZURE.json), under `discussion`).

- **The agent and the generated tests missed different defects.** Of the 22, gpt-6.3-astra found 19 in all five runs, and three in at most one run of five. Each of the three drops accented letters, but only from a name of more than 102 characters. All the generated tests together catch these three, but alone they find 14 of the 22. On my machine, no generated test could find 11 of the 20, mostly lost accents, a gap that a person can close without AI.
- **Used together, they look stronger than either one.** By calculation, all the generated tests and then the agent would find every one of the 22. All the generated tests and then random choice would find 0.979. That is a much smaller lead than the agent had alone. I have not run the combination.
- **Finding a defect does not stop anything by itself.** In my payments platform, a failed extra test is recorded and shown to the auditor of the bank, but only the required tests and the rehearsals decide the verdict. If the auditor overlooks it, the bank counts as ready. I noticed this while I was interpreting these results, and it is not settled yet. Decide what such a finding must do before you invest in finding more.

**What limits these comparisons.** I calculated the intervals after the runs, so they describe the result and do not decide it. A published guide asks for at least 10 runs for each object under test (Arcuri and Briand, 2011), and I made three, and five on Azure. I used one set of instructions, and I wrote the tool that made the defects. I left out the defects that my earlier tests had already found. The models other than gpt-4.1-mini may process data outside the country, so I used them only because all my data is made up.

Yet what surprised me most in this project was a strength of AI. Given the problem and the criteria, it listed accurate hypotheses and user stories. That is my impression, and I did not measure it.

**What this does not show.** I knew the four hidden defects when I listed the limits. I also sorted the errors myself, and someone else might sort them differently.

## 7. "Not finished" has to reach the server that accepts the approval

**What happens.** A status can be correct where it is recorded and missing where the decision is made. Every part can pass its own tests, because the loss happens between them.

**Example.** After the fix, I ran the whole process on Azure three more times.

| Round | Did every run on a correct version finish? | State of the bank | Approval | Verdict of the record |
| --- | --- | --- | --- | --- |
| [12 December, first](../evidence/case-study/EV-CLOUD-E2E-FIRST.20261212.json) | No | Ready | **Accepted** | Fail, for the two reasons in section 2 |
| [12 December, after the fix](../evidence/case-study/EV-CLOUD-E2E.20261212.json) | No | Unknown | Refused | Fail, because my script expected every run to finish |
| [25 December](../evidence/case-study/EV-CLOUD-E2E.20261225.json) | Yes | Ready | Accepted | Pass |
| [27 December](../evidence/case-study/EV-CLOUD-E2E.20261227.json) | No | Unknown | Refused | Fail, because my script expected every run to finish |

All the unfinished runs had passed their 200 required tests. In total, 3 of 8 runs on correct versions did not finish. After the fix, it was the other bank that did not finish, so I have not repeated exactly the same case. The software also changed between rounds. Do not use this as a general rate.

**How to check.** Make one run stop early, for example by giving it a very small limit. Then follow that fact through five points:

1. The record of the run says that it did not finish.
2. The summary says so too.
3. The state becomes Unknown.
4. The approval page shows the reason.
5. The server refuses the approval, even when the request does not come from the page.

Write one test that starts where the run stops and ends where the approval is refused. Separate tests for each point are not enough. If a pipeline makes your release decision, the pipeline has to refuse.

**How to fix it.** Make the outcome of the run a required piece of evidence. [Appendix A](#appendix-a-repeat-the-experiments) shows the effect in a few lines of code.

**What this check does not show.** It does not tell you whether your definition of "finished" is good enough. Mine may not be. Behind the table are 12 bank runs, and the agent submitted its final report in none of them. Three stopped early. The other nine ended without a report, and my system counts that as finished. In four of those nine, the agent had not added a single test. The approval on 25 December rests on two of those four. Decide what an agent must deliver before its run counts as finished.

## 8. Separating judging from exploring has a price for every participant

You do not need a cloud for the three checks. I used Azure because I wanted the platform, not a promise, to keep exploring, judging and approving apart.

I made three decisions myself and did not leave them to AI. Fixed rules decide pass or fail, and a language model never does. Agents have no authority over production. The part that others can reuse is a separate toolkit, [verigate](../README.md).

![Architecture. Bank A has its own boundary with a portal, a queue, a test job, a separate judge, run data and a signing key. Bank B has the same design with its own data and keys. Each bank sends a signed summary to the shared alliance environment, which works out readiness, takes the board's decision and keeps the records. The agents' prompts go to AI models in the same region. There is no connection to production payments.](./figures/architecture.svg)

*Figure 4. What ran on Azure in December 2026. Each large frame is a trust boundary. For the tests, only the signed summary leaves a bank. During the move, approved totals for monitoring leave it too.*

**How the parts keep each other honest.** The queue starts a job, so a run can wait for a person or start again after an interruption. The judge is a separate container with its own identity, and only its image contains the right answers. The signing key stays in the bank's key vault. The alliance can read only the public part of it, so it can check a summary but not create one.

**What has run, and what has not.**

| Part | Where it ran | What I saw |
| --- | --- | --- |
| The whole path, with an earlier AI model | Azure, 4 automated rounds in December | 12 runs, of which 9 finished and 3 stopped early. One round passed ([25 December](../evidence/case-study/EV-CLOUD-E2E.20261225.json)), and three failed |
| The whole path, with gpt-6.3-astra and without AI | Azure, 31 December, 5 rounds each | All 30 runs finished with the right verdict. 4 and 3 rounds passed. The other three failed for one reason that has nothing to do with AI: a move that is approved again is stopped by an alert about old data ([analysis](../evidence/case-study/EV-ANALYSIS-AZURE.json)). I have not fixed that yet |
| Two banks kept apart | Azure | [7 of 7](../evidence/case-study/EV-ACCESS-CLOUD.20261227.json) forbidden requests refused |
| Signed summaries | Azure | A separate check confirmed all 42 signatures of the 14 rounds |
| The judge | Azure and my machine | The same verdicts as the first, handwritten judge in [7,481 of 7,481](../evidence/case-study/EV-PARITY.json) cases, on my machine |
| The comparison of AI models | My machine, then Azure | Compared in section 6 |
| The orders and customer API examples | My machine | Only the judging, not the whole platform |

I have since deleted the environments used until 27 December. You can repeat the last row, and the experiment in section 5, without a cloud ([appendix A](#appendix-a-repeat-the-experiments)).

**What I chose, and what it costs.** This table is my judgement, not a measurement.

| What I chose | What it gives | What it costs | What I rejected, and why |
| --- | --- | --- | --- |
| A judge for each bank, with its own identity | The agent cannot read the right answers. Banks cannot query each other | One more service that is always on, for every bank | One shared judge. It is cheaper and simpler, but the banks have to be isolated from each other |
| Rules judge, and AI only chooses inputs | The same input gets the same verdict | People have to write and maintain the rules | A model as the judge. Its answer can vary, and an auditor has to be able to repeat the verdict |
| Only a signed summary leaves the bank | The board sees no payment | A fact can be lost in the summary, as in section 2 | One central store of all details. In this scenario, the details may not leave the bank |
| Tests run as jobs, started from a queue | Nobody waits for a slow model, and a stopped run can continue | More states to design. Losing one of them caused my failure | Testing inside a web request. A restart would lose the work |

**What Azure charged.** The bill was [USD 17.92 for 25 December and USD 19.89 for 26 December](../evidence/case-study/EV-COST.20261227.json), for one environment with two fictional banks. The first day includes the deployment, and the second may still grow. The largest items on the second day were Container Apps at USD 7.26, logs at 5.23 and the network at 2.64. A security service that covers the whole subscription added 2.35. The bill leaves out people's time, support and tax. Two days are not a monthly forecast.

**What AI adds to a whole run.** I compared the five rounds with gpt-6.3-astra and the five without AI ([analysis](../evidence/case-study/EV-ANALYSIS-AZURE.json)). Both modes reached the right verdict in 15 of 15 runs, because the rules judge. With AI, a run took a median of 78 s until an expert could review the description of the old system, and 92 s from there to the verdict. Without AI, it was 28 s and 35 s. AI cost USD 1.20 for each run at list prices. For that, the agent described the old system and added tests.

**Scalability.** Each participant gets its own copy of everything in its frame, which Microsoft calls the [Deployment Stamps pattern](https://learn.microsoft.com/azure/architecture/patterns/deployment-stamp). The parts that all participants share set the limit.

| Part | What I measured | What it means |
| --- | --- | --- |
| Reading the status | On 31 December, 95% of answers within 0.86 s for 20 readers at once, 1.36 s for 40 and 3.31 s for 80, without an error in 17,449 requests ([record](../evidence/case-study/EV-LOAD.20261231-azure.json)). On 27 December, 0.91, 1.18 and 1.42 s ([record](../evidence/case-study/EV-LOAD.20261227.json)) | My target of one second holds for about 20 readers. One job sent all requests, so the limit may be that of the sender |
| The shared monitor | 27 reports a second on Azure SQL, of a planned 100 ([record](../evidence/case-study/EV-MONITOR-CLOUD.20261231-azure.json)) | It met its target of 5 s with 1.1 s, but not at the planned load. Only one copy runs |
| The shared AI quota | The agent with gpt-6.3-astra used about 79,000 tokens a minute in the first comparison of section 6, and the quota is 200,000. On Azure, two agents with it ran for 40 minutes without a refusal. Then the service refused about three quarters of the requests for 20 minutes. Two agents with each of three faster models reached the same quota and had requests refused from the start | **Probably the first limit:** by calculation, two or three agents at once. More than two were not tried. Two banks may start six runs. A run that cannot reach the model ends unfinished |
| More participants | 3, 5 and 8 on my machine. When one stopped, the others became ready and the approval was refused ([record](../evidence/case-study/EV-ISOLATION.json)) | The separation holds in the program. It says nothing about capacity on Azure |

Judging needs neither AI nor the quota, so a formal test can grow without them.

**Observability.** Two systems watch, and only one of them decides. Fixed rules with their own state stop a move, and Azure Monitor informs people from logs. In my records, the rules raised the alert within 1.1 s (95% of 8 injected problems), and stop the move in the same cycle. The notification came 68 s after such an alert in one case, and 259 s after an agent had stopped in another ([record](../evidence/case-study/EV-ALERTS.20261227.json)). A rule that must react in seconds should therefore not depend on logs. Each run has an ID that connects its steps, versions, verdict and token use. Prompts and messages are never logged.

Two gaps remain. Three of the six alert rules have fired, and **no person has ever answered one**. And one failure left no trace in the application's own logs, because the sign-in component in front of it had lost the request. The rules saw the missing data and stopped the move, but I found the cause only two days later.

## 9. The records support the checks, not how often you will need them

The status column has three values: built and tried, built but not tried, and design only. Every result is a measurement.

| Evaluation | Sample | Result | Limitation | Status |
| --- | --- | --- | --- | --- |
| Follow an unfinished run on Azure ([section 7](#7-not-finished-has-to-reach-the-server-that-accepts-the-approval)) | 4 rounds | Accepted once, before the fix. Refused twice, after it. In one round, nothing stopped early. **3 of the 4 records are marked fail**, for the reasons in section 7 | One account played every role | Built and tried |
| Judge with the wrong settings ([steps](./verification.md#4-judge-every-participant-with-its-own-settings)) | 12 responses | 12 pass with the right settings, 8 fail with the wrong ones | I caused it on purpose | Built and tried |
| Generated tests ([record](../evidence/case-study/EV-DERIVED.json)) | 4 defective versions | Found 4 of 4. Required tests found 1 of 4 | I knew the defects | Built and tried |
| Small errors ([record](../evidence/case-study/EV-MUTATION.json)) | 110 errors | All tests together missed 28 | I sorted them myself | Built and tried |
| AI against random choice ([27](../evidence/case-study/EV-HOLDOUT.20261227.json) and [31 December](../evidence/case-study/EV-HOLDOUT.20261231.json)) | 2 × 20 defects, 60 runs for each model | **gpt-4.1-mini: AI 0.05, random 0.309. gpt-6.3-astra: AI 0.95, random 0.893. The lead of 0.057 (0.007 to 0.108) is below the 0.10 set in advance** | Three runs for each defect, where a guide asks for 10. One set of instructions | Built and tried |
| The same comparison on Azure ([record](../evidence/case-study/EV-HOLDOUT.20261231-azure.json)) | 40 other defects, 200 runs for each of 5 models | **No advantage shown: AI 0.52, random 0.496.** On the 22 defects without a refused request, a view chosen after the run: 0.882 and 0.822 | Refused requests stopped 83 of the 200 runs of the newest model | Built and tried |
| AI after a fixed list of tests (records of [2 November](../evidence/case-study/EV-MODEL.json), [12 December](../evidence/case-study/EV-MODEL.20261212.json) and [27 December](../evidence/case-study/EV-MODEL.20261227.json)) | 20 chances in each round | Found 15, then 10, then 10. **The first result did not repeat** | I do not know why. The defects were reused | Built and tried |
| One bank tries to reach another ([record](../evidence/case-study/EV-ACCESS-CLOUD.20261227.json)) | 7 attempts | All 7 were refused. **The record is marked fail**, because its Internet test was inconclusive | From one bank only. Both banks share one tenant | Built and tried |
| Outgoing Internet access ([record](../evidence/case-study/EV-EGRESS.20261227.json)) | 2 addresses of one host | Connected to 0 of 2 when blocked, 2 of 2 when allowed, and 0 of 2 when blocked again | One port only | Built and tried |
| Approval by two different people on Azure | None | No result | One account played every role | Built but not tried |
| Loss of a zone or a region | None | No result | No second region exists | Design only |

**Three limitations matter most.** I wrote the systems, the defects, the rules and the tests, and I knew the defects when I listed the limits. All data is made up, so nothing here shows how often each problem occurs in real migrations. Nobody outside the project has used the method yet.

## 10. Next week, start with one message type and one stopped run

**A 30-minute exercise.** Take the last test report that led to an approval. Look for three things: the settings used to judge, a named owner for each expected result, and the outcome of the run itself. Mark each one as present or missing. Thirty minutes is a suggested limit. I have not timed it with other people.

Then choose one message type and two participants with different settings.

1. **Write each rule as one sentence.** *You are done when* every rule has an owner who can change it.
2. **Judge a trusted version twice,** with the right settings and with the wrong ones. *You are done when* every report names its settings.
3. **Test each limit,** on the trusted version first. *You are done when* each failure is marked as a defect or an open question, and has an owner.
4. **Stop one run early** and follow it to the approval. *You are done when* the server refuses and says why.
5. **Try an AI agent last, if at all.** Compare it with random choice and with the generated tests, using the same number of tests. *You are done when* you can name what it found and they did not, and when it is decided who acts on a failed extra test. Until it wins such a comparison, treat it as optional, and do not make a pass depend on it.

On my own next project, I will also spend more time on defining the scope, and on working out what can and cannot be built.

The [verification guide](./verification.md) has commands for steps 2, 3 and 5.

## 11. Skip this when a simpler check already covers your risk

| Alternative | Choose it when | Keep in mind |
| --- | --- | --- |
| Run the old and new systems side by side | The old system is still there, and you may use realistic data | It shows that results differ, not which rule was broken. Changes that you wanted also appear |
| Check only the format | A wrong value would do little harm | A name that was cut short can still have a valid format |
| Use the testing tools you have | Your team already knows them | Decide where to record the settings, the rule numbers and the unfinished runs |
| Write the judge as ordinary code | The rules are too complex for a data file | Rule owners will find it harder to review |

[Appendix G](#appendix-g-other-tools) names some tools.

**Do not use this method when:**

- a format check and a few tests already cover what can go wrong;
- nobody owns the rules, so nobody can answer the open questions;
- the right answer depends on outside information that you cannot record;
- you want to judge free text or the quality of AI output.

**One shared judge is enough** when your participants do not have to be isolated from each other. It is cheaper, and all three checks still work.

## 12. What would make me withdraw each claim

| Claim | I would withdraw it if | How to check |
| --- | --- | --- |
| One change reveals each problem | You have one of the three problems, and the matching change shows nothing | Apply section 3 to a past incident of your own |
| Most missed errors that matter need a decision, not a test | You sort your own missed errors, and most need only a test | Use the table in section 6. This claim is the weakest, because it rests on one example and my own sorting |
| An unfinished run is refused once its outcome is required | A run is unfinished, its outcome is required, and the bank is still Ready | Stop a run early, as in section 7. Records: [before](../evidence/case-study/EV-CLOUD-E2E-FIRST.20261212.json), [after](../evidence/case-study/EV-CLOUD-E2E.20261212.json), [again](../evidence/case-study/EV-CLOUD-E2E.20261227.json) |

**What I have not shown yet:**

- that the method works for anyone else;
- how often each problem occurs;
- approval by different people on Azure, or more than two banks there;
- that my definition of "finished" is strict enough;
- how the comparison on Azure ends when no request is refused.

## 13. Find out why the count misleads you before you add tests

Before you add tests, find out whether the pass count misleads you through a wrong expectation, a missing case or an unfinished run, because more tests fix only the second.

In my case, the worst problem was not a missing test. It was a true fact that never reached the decision.

**If the last run behind your most recent approval had not finished, would you have known?**

## Appendix A. Repeat the experiments

**Wrong settings (section 5).** Install the toolkit as described in the [README](../README.md), and run the three commands in [step 4 of the verification guide](./verification.md#4-judge-every-participant-with-its-own-settings). The first judgement reports 12 passes. The second reports 8 failures and 4 passes. No JSON record holds this result, so you have to repeat it to check it.

**Unfinished run (section 7).** The evidence below is the same both times. Only the second check asks whether the run was completed.

```python
from datetime import UTC, datetime
from verigate.governance import Evidence, Requirement, assess

now = datetime(2026, 12, 12, tzinfo=UTC)
evidence = [Evidence("cases", "passed", now), Evidence("drill", "passed", now), Evidence("run-completed", "undetermined", now)]

print(assess([Requirement("cases"), Requirement("drill")], evidence, now).status)  # Ready
print(assess([Requirement("cases"), Requirement("drill"), Requirement("run-completed")], evidence, now).status)  # Unknown
```

The toolkit does not include the test from the stopped run to the refused approval, because those connections are part of your own system.

**Generated tests and small errors (section 6).** You can repeat both for the orders and customer API examples with `verigate evaluate --check evidence`. The payments numbers are fixed copies. Measuring them again requires the case study's own system. The Azure and AI results would not repeat exactly.

## Appendix B. Measurements

Dates are in UTC, in 2026. "Commit" is the version of the case study's source, which is not public. A dash means that no record names a commit.

| Record | Date | Commit | Verdict of the record | Used in |
| --- | --- | --- | --- | --- |
| [EV-CLOUD-E2E, first](../evidence/case-study/EV-CLOUD-E2E-FIRST.20261212.json) | 12 December | `fe63622` | fail | 1, 2, 7, 9, 12 |
| [EV-CLOUD-E2E, after the fix](../evidence/case-study/EV-CLOUD-E2E.20261212.json) | 12 December | `ce3a2c2` | fail | 7, 9, 12 |
| [EV-CLOUD-E2E](../evidence/case-study/EV-CLOUD-E2E.20261225.json) | 25 December | `f1bd72c` | pass | 7, 9 |
| [EV-CLOUD-E2E](../evidence/case-study/EV-CLOUD-E2E.20261227.json) | 27 December | `8009724` | fail | 7, 9, 12 |
| [EV-DERIVED](../evidence/case-study/EV-DERIVED.json) | 25 November | `8c0a872` | measured | 6, 9 |
| [EV-MUTATION](../evidence/case-study/EV-MUTATION.json) | 25 November | `8c0a872` | measured | 6, 9 |
| [EV-HOLDOUT](../evidence/case-study/EV-HOLDOUT.20261227.json) | 27 December | `8009724` | measured | 6, 9 |
| [EV-HOLDOUT](../evidence/case-study/EV-HOLDOUT.20261231.json) | 31 December | `2eb0689` | measured | 6, 9 |
| [EV-MODEL](../evidence/case-study/EV-MODEL.json) | 2 November | - | measured | 9 |
| [EV-MODEL](../evidence/case-study/EV-MODEL.20261212.json) | 12 December | `ce3a2c2` | measured | 9 |
| [EV-MODEL](../evidence/case-study/EV-MODEL.20261227.json) | 27 December | `8009724` | measured | 9 |
| [EV-MODEL](../evidence/case-study/EV-MODEL.20261231.json), [EV-SELECT](../evidence/case-study/EV-SELECT.20261231.json) | 31 December | `c22545f` | measured | F |
| [EV-ANALYSIS](../evidence/case-study/EV-ANALYSIS.json) | calculated from the records of 27 and 31 December | - | measured | 6, 9 |
| [EV-HOLDOUT](../evidence/case-study/EV-HOLDOUT.20261231-azure.json) | 31 December, on Azure | - | measured | 6, 9 |
| [EV-THROTTLING](../evidence/case-study/EV-THROTTLING.20261231-azure.json) | 31 December, on Azure | - | measured | 6 |
| [EV-ANALYSIS-AZURE](../evidence/case-study/EV-ANALYSIS-AZURE.json) | calculated from the records of 31 December on Azure | - | measured | 6, 8, 9 |
| [EV-LOAD](../evidence/case-study/EV-LOAD.20261231-azure.json), [EV-MONITOR-CLOUD](../evidence/case-study/EV-MONITOR-CLOUD.20261231-azure.json) | 31 December, on Azure | `08abe8e` | measured, pass | 8 |
| [EV-ACCESS-CLOUD](../evidence/case-study/EV-ACCESS-CLOUD.20261227.json) | 27 December | `8009724` | fail | 9 |
| [EV-EGRESS](../evidence/case-study/EV-EGRESS.20261227.json) | 27 December | `8009724` | pass | 9 |
| [EV-COST](../evidence/case-study/EV-COST.20261227.json) | 27 December | `8009724` | measured | 8 |
| [EV-MONITOR-CLOUD](../evidence/case-study/EV-MONITOR-CLOUD.20261227.json) | 27 December | `8009724` | pass | 8 |
| [EV-ALERTS](../evidence/case-study/EV-ALERTS.20261227.json) | 27 December | - | measured | 8 |
| [EV-LOAD](../evidence/case-study/EV-LOAD.20261227.json) | 27 December | - | measured | 8 |
| [EV-ISOLATION](../evidence/case-study/EV-ISOLATION.json) | 27 December | - | pass | 8 |
| [EV-PARITY](../evidence/case-study/EV-PARITY.json) | 25 November | `8c0a872` | pass | Appendix C |
| [EV-PORTABILITY](../evidence/case-study/EV-PORTABILITY.json) | 25 November | `8c0a872` | pass | Appendix C |
| [EV-ORACLE](../evidence/case-study/EV-ORACLE.20261212.json) | 12 December | `ce3a2c2` | pass | Appendix C |
| [VG-DERIVED](../evidence/VG-DERIVED.json), [VG-MUTATION](../evidence/VG-MUTATION.json), [VG-PORTABILITY](../evidence/VG-PORTABILITY.json) | can be regenerated | - | measured, measured, pass | Appendices C and D |

**Older access records.** Two earlier rounds also refused the attempts to reach another bank ([2 November](../evidence/case-study/EV-ACCESS-CLOUD.json), [12 December](../evidence/case-study/EV-ACCESS-CLOUD.20261212.json)). The November record wrongly counts a local address error in its Internet test as a refusal. The later two call it inconclusive and are therefore marked fail. The separate test with a control, EV-EGRESS, answered that question for one host and one port.

## Appendix C. How the toolkit works

*This appendix is for people who will build a judge.*

You can do the three checks with a spreadsheet and a small script. I needed something that several examples could share. I therefore moved the rules out of the program and into one file, which people review. The toolkit calls this file a *domain pack*. It is used in three ways:

- **To judge results.** The judge calculates the right answer from the input and the participant's settings. Every failure names the rule that was broken. A test that cannot be judged is Incomplete, never passed.
- **To create tests.** The generated tests in section 6 come from the limits in this file.
- **To limit the AI agent.** The agent may request only the kinds of test that the file allows. It cannot see the right answers. If it claims to have found a defect, the claim counts only when a test it names really failed.

People make the final decision. They approve one fixed copy of the evidence, so it cannot change afterwards. The toolkit's rules refuse approval by an agent or by the person who prepared that copy, and they count each person only once.

**Did the new judge give the same answers as the old one?** Yes. I saved 7,481 results from my first, handwritten judge for payments. The new one reproduced all of them ([EV-PARITY](../evidence/case-study/EV-PARITY.json)). This shows that the change was safe for those results. It does not prove that the answers are right.

**Is there less code?** Not in total. The code written only for the payments example fell from 387 lines to 43 ([EV-PORTABILITY](../evidence/case-study/EV-PORTABILITY.json) and EV-PARITY). In exchange, there is a shared program of 2,229 lines and a payments file of 1,370 lines ([VG-PORTABILITY](../evidence/VG-PORTABILITY.json)). The benefit is that people can review a rule change without reading a program, and that the next example can use the same judge.

**Can another example really use it?** I added the customer API after the judge was finished. The judge needed no change. One helper tool for measurements did, because it assumed a field name that the first two examples happened to share. I wrote this example myself too, so I do not know how easy it would be for someone else.

**Why I started this work.** In the payments example, my judge found all 24 errors that I had planted, with no false alarms ([EV-ORACLE](../evidence/case-study/EV-ORACLE.20261212.json)). That sounds excellent, but it proves little. I had written the errors, the tests, the right answers and the judge myself. I could not answer the obvious question: would it find an error that I had not planted?

**What it costs to use.** Someone has to write and maintain the rules. You also have to learn the toolkit's small language for writing them. A rule that this language cannot express requires a change to the shared judge.

## Appendix D. What the generated tests found

I tried the method on three made-up migrations.

| Example | What changes | Where I measured it |
| --- | --- | --- |
| Payments (the case study) | A fictional group of regional banks moves a shared payment system to a new message format, ISO 20022 | On my own machine and on Azure |
| Orders | A retailer's suppliers move from fixed-width text files to an API | On my own machine |
| Customer API | A software company moves its customers to version 2 of an API | On my own machine |

The last column counts the generated tests that exposed the defect. They fail on the defective version and pass on the correct one.

| Example | Defect | Tests I wrote by hand | Generated tests that exposed it |
| --- | --- | --- | --- |
| Payments | Payment details and names are cut short | Found (20 of 200 fail) | 7 of 85 |
| Payments | Long names in full-width characters are cut | **Missed** (200 of 200 pass) | 6 of 85 |
| Payments | Addresses with non-English characters are cut | **Missed** (200 of 200 pass) | 1 of 85 |
| Payments | The payment reference is cut at 30 characters | **Missed** (200 of 200 pass) | 1 of 85 |
| Orders | A postal code loses its leading zero, and the total covers only the first 20 lines | **Missed** (12 of 12 pass) | 3 of 75 |
| Customer API | Long names are cut, negative balances are wrong, and only the first 5 tags are kept | **Missed** (12 of 12 pass) | 7 of 52 |

The records are [EV-DERIVED](../evidence/case-study/EV-DERIVED.json) for payments and [VG-DERIVED](../evidence/VG-DERIVED.json) for the others.

**Questions from the correct versions.** Six of the 85 payment tests also failed to pass on the versions that I believed were correct. They raised four questions that nobody had answered:

- What should happen to an identifier longer than 35 characters? The system cut it without a warning.
- What should happen to an address line longer than 70 characters? The system cut that too.
- Is an empty address line allowed? The system produced an invalid message.
- What if an identifier contains an invisible control character? The program stopped with an error.

It is tempting to delete these six tests because the system is "correct". That would hide the questions. The rule owner has to answer them.

**Small errors in all three examples.** The totals leave out errors that simply crashed the program, so they can differ between the two columns. For payments, I left out the six open questions above.

| Example | Missed by my handwritten tests | Missed after adding the generated tests |
| --- | ---: | ---: |
| Payments | 47 of 110 | 31 of 110 |
| Orders | 34 of 82 | 7 of 76 |
| Customer API | 25 of 50 | 6 of 49 |

These numbers are not success rates for finding real defects. The records are [EV-MUTATION](../evidence/case-study/EV-MUTATION.json) and [VG-MUTATION](../evidence/VG-MUTATION.json).

**A warning from the orders example.** Three of its seven missed errors showed that the converter never checks the last line of the input file, which marks its end. It would accept a file that had been cut off. My rules described only the output, so they could not reveal this.

## Appendix E. The 28 missed errors

The numbers are those in [EV-MUTATION](../evidence/case-study/EV-MUTATION.json), under `mandatory+baseline_probes+derived`. The record lists the errors. The sorting is mine and is not part of the record.

| Group | Errors | Numbers | Reason |
| --- | ---: | --- | --- |
| No valid input shows a difference | 11 | GW-041, GW-043, GW-044, GW-048, GW-051, GW-053, GW-057, GW-094, GW-112, GW-113, GW-114 | The code runs only in the versions with planted defects, the default value is never used, or both sides of the limit give the same result |
| No rule covers that part of the output | 1 | GW-070 | The message number |
| No rule covers that part of the output | 2 | GW-071, GW-072 | The format of the creation time |
| No rule covers that part of the output | 5 | GW-106, GW-107, GW-108, GW-109, GW-110 | The count of submissions |
| The rules do not say what is correct | 3 | GW-075, GW-078, GW-081 | Where to cut three kinds of identifier that are too long |
| The rules do not say what is correct | 1 | GW-096 | Where to cut an address line that is too long |
| The rules do not say what is correct | 1 | GW-099 | Where to cut a purpose code that is too long |
| No test reaches that exact limit | 3 | GW-033, GW-034, GW-035 | Text of 560 and 561 characters |
| No test reaches that exact limit | 1 | GW-052 | Text of 141 characters |

Counted as separate questions, the 13 errors that need a decision come down to 8: three parts of the output without a rule, and five kinds of value that can be too long. The 4 errors that need a test come down to 2 limits.

## Appendix F. Three rounds with AI after a fixed list

There were four hidden defects to find. The fixed list had one chance at each, so its best possible score is 4. Each AI set-up had five chances at each, so its best possible score is 20. The agent software and its instructions changed between the first two rounds.

| Method | [2 November](../evidence/case-study/EV-MODEL.json) | [12 December](../evidence/case-study/EV-MODEL.20261212.json) | [27 December](../evidence/case-study/EV-MODEL.20261227.json) | Average tests per run | Average AI cost per run (USD) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed list, no AI | 1/4 | 1/4 | 1/4 | 28 / 28 / 28 | none |
| gpt-4.1-mini | 8/20 | 6/20 | 8/20 | 12.4 / 9.2 / 13.0 | 0.011 / 0.008 / 0.010 |
| Fixed list, then gpt-4.1-mini | 15/20 | 10/20 | 10/20 | 42.3 / 40.8 / 39.5 | 0.011 / 0.009 / 0.008 |
| gpt-4o | 10/20 | 2/20 | 3/20 | 10.8 / 8.0 / 9.3 | 0.084 / 0.072 / 0.072 |
| Fixed list, then gpt-4o | 10/20 | 6/20 | 7/20 | 39.4 / 37.1 / 39.5 | 0.086 / 0.067 / 0.078 |

The last two columns show the three rounds in order. They include a fifth scenario that had no hidden defect. The costs are calculated from list prices and the amount of text processed. They are not from a bill.

This table does not tell you which method is best. The methods used different numbers of tests, I reused the same defects, and I had used one of them while writing the instructions for the AI. That is why I made the comparison in section 6, with new defects and equal numbers of tests. In the comparison of 27 December, 7 of the 20 defects could not be found by any test in the generated set. In the 20 runs in which the agent ran no extra test, the other two methods got no extra test either, so all three score zero there. Without those runs, the averages are 0.075, 0.463 and 0.254, in the same order.

**Five models in December.** On [31 December](../evidence/case-study/EV-MODEL.20261231.json), I ran the same scenarios with five models and with higher limits on time and text. The [second column of results](../evidence/case-study/EV-SELECT.20261231.json) uses the 20 defects of 27 December, whose results I knew. I used both only to choose the model for the comparison in section 6.

| Model | Fixed list, then the model: hidden defects | 20 known defects: AI | Random choice | Average AI cost per run (USD) |
| --- | ---: | ---: | ---: | ---: |
| gpt-6.3-astra | 20/20 | 0.85 | 0.829 | 0.637 |
| gpt-6.2-sol | 20/20 | 0.767 | 0.781 | 0.167 |
| gpt-6-luna | 17/20 | 0.5 | 0.757 | 0.009 |
| gpt-5.4-mini | 10/20 | 0.35 | 0.643 | 0.074 |
| gpt-4.1-mini | 8/20 | 0.05 | 0.231 | 0.007 |

Random choice differs between the rows because it gets as many tests as that model used.

## Appendix G. Other tools

- **Side by side:** [Diffy](https://github.com/opendiffy/diffy).
- **Testing tools:** [Hypothesis](https://hypothesis.readthedocs.io/), [Schemathesis](https://schemathesis.readthedocs.io/), [Pact](https://docs.pact.io/) and [Great Expectations](https://docs.greatexpectations.io/). Schemathesis accepts your own checks, and Great Expectations can [compare columns row by row](https://greatexpectations.io/expectations/expect_column_pair_values_to_be_equal/).
- **Mutation testing in Python:** [mutmut](https://github.com/boxed/mutmut) or [Cosmic Ray](https://github.com/sixty-north/cosmic-ray), if your tests run in the usual way. I wrote a small one because my tests return results such as Failed or Incomplete instead of stopping with an error.

If you still have the old system, combine both methods. Differences in realistic data can show you limits that you forgot to list.

Two more guides are close to this paper. The [Strangler Fig pattern](https://learn.microsoft.com/azure/architecture/patterns/strangler-fig) says to remove old parts only after the new system is validated. The checks here are one concrete way to say what "validated" means for each participant. [Model-based testing](https://learn.microsoft.com/archive/msdn-magazine/2013/december/model-based-testing-an-introduction-to-model-based-testing-and-spec-explorer) describes the expected behaviour once and generates tests and expected results from it. I use the same description to limit what an AI agent may try, and I test the description itself.

## Appendix H. Words used in this paper

| Word | Meaning |
| --- | --- |
| Participant | An organisation that uses the system with its own settings, such as a bank, a seller or a customer company |
| Trusted version | A version of a program that you believe is correct. The toolkit's guides call it a *reference build* |
| Judge | The program that decides whether a test passes. The research literature and the toolkit's guides call it a *test oracle* |
| Rule | A sentence that says what correct output is, for example "the full name must be kept". The *rule owner* is the person who may decide or change it |
| Run | Carrying out the whole set of tests once for one participant |
| Required tests | The fixed set of 200 tests that every bank has to pass |

## Appendix I. How AI was used, and references

All data, banks, sellers, customer companies and formats are made up, and no customer material is included. ISO 20022 is a real standard, but the payment rules in this paper are invented. They are not the rules of any real payment system.

I built the case study and the toolkit, and wrote and edited this paper, with AI assistance. The problem framing, the design decisions, the evaluation design and the interpretation of the measurements are mine.

The payments numbers are fixed copies with a [record of where they came from](../evidence/case-study/PROVENANCE.json).

Testing research:

- E. T. Barr, M. Harman, P. McMinn, M. Shahbaz and S. Yoo, "The Oracle Problem in Software Testing: A Survey", IEEE Transactions on Software Engineering 41(5), 2015. How to know the right answer, section 5. <https://doi.org/10.1109/TSE.2014.2372785>
- G. J. Myers, C. Sandler and T. Badgett, *The Art of Software Testing*, 3rd ed., Wiley, 2011. Testing at the limits (boundary-value analysis), section 6.
- R. A. DeMillo, R. J. Lipton and F. G. Sayward, "Hints on Test Data Selection: Help for the Practicing Programmer", Computer 11(4), 1978. The origin of mutation testing, section 6. <https://doi.org/10.1109/C-M.1978.218136>
- Y. Jia and M. Harman, "An Analysis and Survey of the Development of Mutation Testing", IEEE Transactions on Software Engineering 37(5), 2011. Errors that make no difference (equivalent mutants), section 6. <https://doi.org/10.1109/TSE.2010.62>
- S. Mera, "Model-Based Testing: An Introduction to Model-Based Testing and Spec Explorer", MSDN Magazine 28(12), December 2013. <https://learn.microsoft.com/archive/msdn-magazine/2013/december/model-based-testing-an-introduction-to-model-based-testing-and-spec-explorer>

Research on comparisons and on AI in testing, read on 31 December 2026:

- A. Arcuri and L. Briand, "Adaptive Random Testing: An Illusion of Effectiveness", ISSTA 2011. <https://doi.org/10.1145/2001420.2001452>
- A. Arcuri and L. Briand, "A Hitchhiker's Guide to Statistical Tests for Assessing Randomized Algorithms in Software Engineering", Simula report 2011-13, 2011. <https://cms.simula.no/sites/default/files/publications/Simula.simula.670.pdf>
- G. Klees, A. Ruef, B. Cooper, S. Wei and M. Hicks, "Evaluating Fuzz Testing", ACM CCS 2018. <https://arxiv.org/abs/1808.09700>
- M. Schäfer, S. Nadi, A. Eghbali and F. Tip, "An Empirical Evaluation of Using Large Language Models for Automated Unit Test Generation", IEEE Transactions on Software Engineering, 2024. <https://arxiv.org/abs/2302.06527>
- G. Wang, Q. Xu, L. Briand and K. Liu, "Mutation-Guided Unit Test Generation with a Large Language Model", preprint, 2025. <https://arxiv.org/abs/2506.02954>
- A. Abdullin, P. Derakhshanfar and A. Panichella, "Test Wars: A Comparative Study of SBST, Symbolic Execution, and LLM-Based Approaches to Unit Test Generation", preprint, 2025. <https://arxiv.org/abs/2501.10200>
- L. Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena", NeurIPS 2023. <https://arxiv.org/abs/2306.05685>
- S. Ouyang, J. M. Zhang, M. Harman and M. Wang, "An Empirical Study of the Non-determinism of ChatGPT in Code Generation", ACM TOSEM, 2025. <https://arxiv.org/abs/2308.02828>
- R. Just et al., "Are Mutants a Valid Substitute for Real Faults in Software Testing?", FSE 2014. <https://doi.org/10.1145/2635868.2635929>

Public report on a real migration, read on 31 December 2026:

- Financial Conduct Authority, Final Notice: TSB Bank plc, 20 December 2022, paragraphs 4.200 to 4.205. <https://www.fca.org.uk/publication/final-notices/tsb-bank-plc-2022.pdf>

Microsoft guidance, read on 28 December 2026:

- Architecture strategies for testing, Azure Well-Architected Framework. <https://learn.microsoft.com/azure/well-architected/operational-excellence/testing>
- Mutation testing, .NET documentation. <https://learn.microsoft.com/dotnet/core/testing/mutation-testing>
- Deployment gates concepts, Azure Pipelines. <https://learn.microsoft.com/azure/devops/pipelines/release/approvals/gates?view=azure-devops>
- AI agent orchestration patterns, Azure Architecture Center. <https://learn.microsoft.com/azure/architecture/ai-ml/guide/ai-agent-design-patterns>
- Migration preparation, Cloud Adoption Framework. <https://learn.microsoft.com/azure/cloud-adoption-framework/migration/preparation-compatibility>
- Deployment Stamps pattern, Azure Architecture Center (read on 31 December 2026). <https://learn.microsoft.com/azure/architecture/patterns/deployment-stamp>
- Strangler Fig pattern, Azure Architecture Center. <https://learn.microsoft.com/azure/architecture/patterns/strangler-fig>

Standards and tools:

- ISO 20022 message catalogue. <https://www.iso20022.org/catalogue-messages>
- verigate: [README](../README.md), [configuration guide](./configuration.md), [verification guide](./verification.md), [evidence](../evidence/README.md).
