# Book ontology vs CS2023 — comparison report

N.Shahhoseini · 23 October 2026 · GenoLOM

## Two different kinds of ontology

| | Book (OpenStax *Introduction to Computer Science*) | CS2023 (ACM/IEEE-CS/AAAI) |
|---|---|---|
| What it describes | Domain concepts and how they are defined | A curriculum: what to teach, at what tier, for how long, to what skill level |
| Main unit | 1,255 concepts | 166 knowledge units → 2,631 topics |
| Hierarchy | Part › chapter › section › subsection; 690 is-a links | Competency area › KA › KU › topic › sub-topic (3 levels) |
| Prerequisites | 2,305 concept→concept (used in a definition) | 250 unit→unit (from model courses, expert-authored) |
| Educational layer | none | tiers, core hours, 1,347 outcomes with skill levels, dispositions, 28 courses, 22 tasks |
| Definitions | 1,086 (+30 alternate senses) | none |

## Matching protocol (fixed before results)

Case, punctuation, hyphens and plurals normalised. A concept matches a topic when one of its labels appears as a whole phrase in the topic text or its examples. Acronyms match case-sensitively. Cross-reference codes and generic hub concepts are excluded. Spot check of 25 random pairs each (author judgement, needs expert confirmation): multi-word labels ≈ 96 % correct, single-word labels ≈ 60 %.

## Coverage

- **Book → CS2023:** 424 of 1,255 book concepts (34 %) appear in at least one CS2023 topic. Best: Ch 1, 4, 5, 6, 7 (43–46 %). Weakest: Ch 10–13, enterprise architecture, web and cloud development (17–23 %), and Ch 8 data management (25 %).
- **CS2023 → book:** of the 426 top-level CS Core topics, between **33 % (multi-word matches only)** and **77 % (all matches)** contain a book concept. Weighted by CS Core hours: 76 % (all matches).

| KA | Top-level topics covered | CS Core covered |
|---|---|---|
| PDC | 91 % | 89 % |
| OS | 90 % | 100 % |
| SF | 86 % | 91 % |
| AL | 83 % | 85 % |
| SDF | 81 % | 81 % |
| SEC | 78 % | 85 % |
| AR | 74 % | 75 % |
| FPL | 73 % | 85 % |
| DM | 71 % | 65 % |
| SPD | 69 % | 4 of 5 |
| SEP | 68 % | 60 % |
| SE | 68 % | 83 % |
| NC | 66 % | 67 % |
| HCI | 62 % | 61 % |
| MSF | 51 % | 47 % |
| AI | 48 % | 72 % |
| GIT | 48 % | 56 % |

## Relations

- **Is-a:** 111 book is-a links have both ends matched; 60 (54 %) are consistent with CS2023's topic tree.
- **Prerequisites:** cannot be validated at this granularity. With reliable (multi-word) matches, only 52 book "requires" links connect two different CS2023 units. Only 7 of those have both units inside CS2023's prerequisite graph: 0 agree, 1 is reversed.

## Implications for GenoLOM

1. The matching rule changes CS Core coverage from 33 % to 77 %. Fix the rule and report a sensitivity analysis.
2. The book is a good reference for systems, OS, algorithms and programming. It is weak for AI, graphics, HCI and mathematics, and it adds enterprise, web and cloud material that CS2023 does not cover.
3. Use CS2023 as the held-out reference for evaluation (Option C), restricted to the KAs the book covers well, or report results per KA.
4. Use CS2023 prerequisites, tiers and hours for the educational layer (dependency criterion, TypicalLearningTime). Do not use them to validate book prerequisites.

## Files

- `book_concept_to_cs2023_topic.csv`: every match (2,452 pairs), with an `expert_valid` column
- `book_concept_summary.csv`: best unit, knowledge area and tier for each concept
- `cs2023_topic_coverage.csv`: which book concepts cover each topic
- `crosswalk.py`, `analyse.py`, `crosswalk_stats.json`
