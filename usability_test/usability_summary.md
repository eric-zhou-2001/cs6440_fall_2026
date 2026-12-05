# Diabetes Dashboard: Usability Test Summary
## Overview

Two participants tested the dashboard. Each person completed five tasks, answered questions to check their understanding and gave written feedback. Since only two people participated, these are early findings.

**What went well**
- Nine of ten task attempts were completed without help, and one needed a hint.
- Both participants liked the charts and layout.

**What was difficult**
- Both participants had trouble searching for patients.
- The unusually low result was difficult to understand, with ease scores of 2 and 3 out of 7. Neither participant could fully explain the hollow grey dot.
- Other feedback included confusing medical terms, a need for clearer explanations, and more information specific to each patient.

**Next steps**
1. Improve patient search and the explanations for unusual results.
2. Make result dates more noticeable and medical terms easier to understand.

## 1. Task Performance

Task outcomes:
- S = completed independently.
- P = completed with a hint.
- F = could not complete.

Ease ratings range from 1 (very hard) to 7 (very easy).

| Task | Participant 1 outcome | Ease | participant 2 outcome | Ease |
|---|---|---|---|---|
| F1: Find Diedra and interpret her latest A1c | S | 5 | S | 7 |
| F2: Find her current medicines | S | 6 | S | 6 |
| F3: Find a question to ask her doctor | S | 7 | S | 6 |
| F4: Interpret Kizzie’s outdated result | S | 5 | S | 2 |
| F5: Interpret Gregorio’s unusually low result | S | 2 | P | 3 |

### Interpretation

-	Participant 1 completed all five tasks independently.
-	Participant 2 completed four tasks independently and needed a hint for F5.
-	No task was marked as a failure.
-	Finding medicines and a question to ask the doctor received consistently high ease ratings.
-	F5 received the lowest ease ratings across both participants.
-	Participant 2 completed F4 independently but rated it difficult, showing that task completion alone does not establish ease of use.

## 2. Understanding Checks

Understanding was scored as correct, partly correct, or wrong. Confidence ratings range from 1 to 5.

| Question | Participant 1 answer | Confidence | Participant 2 answer | Confidence |
|---|---|---|---|---|
| U1: What does the A1c chart show? | Partly correct | 3 | Correct | 4 |
| U2: What does the green goal area mean? | Partly correct | 2 | Correct | 3 |
| U3: What does the hollow grey dot mean? | Wrong | 1 | Partly correct | 2 |
| U4: What would you do next? | Partly correct | 3 | Correct | 5 |

### Interpretation

Neither participant fully explained the hollow grey marker correctly. Their low confidence on this question reinforces the need for clearer explanations of flagged results.

Participant 1 completed every task independently but gave only partly correct or incorrect answers during the understanding checks. This shows why the evaluation should assess both navigation and interpretation.

## 3. Feedback Themes

| Theme | Recorded feedback |
|---|---|
| Visual presentation | Participant 1 appreciated the clear dashboard views. Participant 2 liked the metric visualizations and comparisons over time. |
| Patient search | Both participants identified difficulties with the search interface. |
| Explanations | Participant 1 requested clearer explanations of results, especially unusual values, and more sources. |
| Medical terminology | Participant 1 identified HbA1c and other medical terminology as confusing. |
| Individualized context | Participant 2 wanted more patient-specific context and questioned how the displayed goal related to individual circumstances. |

## 4. Proposed Improvements

The following recommendations are based on the test findings. They are proposals; implementation and follow-up testing have not been confirmed in this summary.

| Priority | Observed finding | Proposed improvement |
|---|---|---|
| High | Both participants struggled to interpret unusual results and the hollow grey marker. | Place a concise explanation beside flagged results describing the flag, its limitations, and the suggested next step. |
| High | Both participants reported search difficulties. | Clarify the patient selector’s label and instructions, then check whether users can find a named patient without assistance. |
| Medium | Participant 2 rated the outdated-result task as difficult. | Review the prominence of result dates and explain that an old measurement does not establish current status. |
| Medium | Participant 1 reported unfamiliar terminology and requested clearer explanations and sources. | Improve nearby plain-language definitions and make existing educational sources easier to find. |
| Future consideration | Participant 2 requested more individualized context. | Clarify the limitations of general goals and consider how future versions could present patient-specific context. |

The team should preserve the visual features participants found useful while improving the wording and visibility of supporting information.

## 5. Limitations and Follow-up

Only two participants were tested, and both were under 40. These findings are preliminary and cannot establish usability for the broader intended patient population. The results identify potential improvements but do not demonstrate that the proposed changes will resolve the problems. One or two additional sessions could examine patient search, interpretation of flagged results, and recognition of outdated measurements. Any follow-up report should record the dashboard version, changes made, and whether participants are new or returning.

## Sources

- Participant 1 questionnaire (https://github.com/eric-zhou-2001/cs6440_fall_2026/blob/main/usability_test/Usability_Questionnaire_participant_1.pdf)
- Participant 2 questionnaire (https://github.com/eric-zhou-2001/cs6440_fall_2026/blob/main/usability_test/Usability_Questionnaire_participant_2.pdf)