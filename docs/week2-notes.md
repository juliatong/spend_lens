# Week 2: SpendLens `/research`

**One line:** an open-book exam. Code finds the right page (or the right web page), Claude answers only from it and cites it, code checks every citation, and anything unverified comes back as "not found".

## Skills (plan buzzwords)

| Skill | What we did |
|---|---|
| **2. RAG** | Chunking (3 strategies), embeddings (Voyage voyage-4), meaning search, keyword search (SQLite FTS5 / BM25), hybrid (RRF) |
| **2. Live search** | Exa `/search` with highlights + objective, routed by a small Claude call (docs vs web) |
| **2. Citations** | Our own structured output `{found, answer, citations}`, checked by code; built behind a swappable `ANSWERERS` registry |
| **4. Evals** | Quote-based labels, recall@1/3/5, a week 2 grid, routing accuracy, a tuned set plus 2 held-out sets |
| **4. Observability** | Every result records the search method, any fallback and its reason, the router and prompt versions, attempts, tokens |

## The pipeline

```
question ─► router (Haiku): needs_web?   (when unsure: documents)
              ├─ no  ─► meaning search over chunks (keyword fallback if Voyage fails)
              └─ yes ─► Exa: highlights, objective, 5 results (recorded for evals, replayed later)
           ─► Claude answers from the passages + cites them
           ─► code checks: source was retrieved · quote is in it · found ↔ citations · numbers quoted
           ─► answer, or "not found" (an unverified answer is withheld, never shown)
```

## Key concepts

1. **Retrieval is the new problem.** Week 1 handed Claude the receipt. Week 2 must first find the passage. If search misses it, the best Claude can honestly say is "not found".
2. **Grade the two halves separately.** recall@k grades search; the grid grades answers. A miss tells you which half to fix.
3. **recall@k** = found / needed, only inside the top k. @5 can't tell rank 1 from rank 4; @1 and @3 can.
4. **Labels hold quotes, not chunk ids.** Quotes survive any re-chunking, like a natural key.
5. **Heading prefix.** "Capped at S$25 per month." alone never says what is capped.
6. **A tiny corpus flatters @5.** Top 5 of 15 chunks is a third of everything. Distractor documents made the test honest.
7. **RRF merges ranks, not scores.** BM25 and cosine are on different scales (km vs kg).
8. **Checks prove a quote exists, not that it supports the answer.** `numbers_are_quoted` narrows the gap: every number must be quoted, a sum of two quoted numbers, or a quoted rate rounded (never money).
9. **Unverified means not found.** A warning can be skimmed; "not found" can't be mistaken for a fact.
10. **Fallbacks are recorded, never silent.** Voyage down → keyword; router fails → documents; Exa down → not found. Each says why.

## Decisions (and why)

| Decision | Choice | Why |
|---|---|---|
| Documents | Synthetic, fictional, with planted traps | Truth by construction; data rule |
| Label format | A list of quotes, partial credit | Some answers need two passages |
| Embeddings | Voyage free tier | Hosted practice; cached so re-runs cost nothing |
| When to use the web | Route first, label `needs_web` | "Always" would answer "my card" questions from other banks' pages |
| Citations | Own structured output (B), swappable | A typed `found` flag; built-in Citations can't combine with structured outputs. A/B in week 4 |
| Vector storage | Plain SQLite + numpy full scan | 55 chunks; an index only adds moving parts |
| Chunking | section_prefix | Best @1 |
| Search | **Meaning, keyword as fallback** | Measured: meaning won on every trap, codes included; plain hybrid let keyword distractors in |
| Unverified answers | Retry once, then "not found" | A wrong number shown as verified is silent |

## Practice: the measured story

| Step | Result | Lesson |
|---|---|---|
| Keyword, 3 docs | 90% @5 | Looked fine, but the test was too easy |
| + 5 distractor docs | 80% @5; lost_context 100% → 0% for bare paragraphs | A harder test exposed what the easy one hid |
| Meaning search | 100% @5, 92% @1 | Synonyms solved |
| Hybrid (RRF) | 95% @5, worse than meaning | Distractors collected votes from both lists |
| + 4 hard exact-code questions | Meaning still rank 1 on all | The textbook weakness didn't show with voyage-4 |
| v1 answers | 29/29 after a label `accept` | The grader was too literal, not Claude |
| v2 + router + web | 32/32, routing 32/32 | |
| Held-out (new wordings) | Docs 10/10; **both web answers withheld** | Claude rounded a rate and added an unquoted date |
| v3 (numbers as quoted, rates may round) | Held-out-2: 10/10, web 5/5 | |
| v3 regression | 30/32: "24 + 6" instead of 30; router flipped on an ambiguous question | A fix can break what worked; one run can be noise |
| v4 + router-v2 | 31/32, 0 silent; 1 safe miss (rounded gold price) | |

## Results

| Set | Routing | recall@5 | Right | Silent |
|---|---|---|---|---|
| Tuned 32 (v4) | 32/32 | 100% | 31/32 (1 withheld) | 0 |
| Held-out, 15 (v2) | 15/15 | 100% | 13/15 (2 web withheld) | 0 |
| Held-out-2, 10 (v3) | 10/10 | 100% | 10/10 | 0 |

Totals: 612 tests, about $1.4 of API spend this week.

## Interview one-liners

- "I grade retrieval and answering separately, so a failure tells me which half to fix."
- "The textbook said hybrid search. I measured: meaning search won on every trap, so keyword became the fallback, for resilience, not recall."
- "My first test was too easy. Five distractor documents exposed a problem it had hidden."
- "Every citation is checked by code. An answer that fails twice is withheld as not found, never shown as verified."
- "A held-out set caught a web-answer bug my tuned set never showed. The fix then broke something else, and the regression run caught that too."

## Known issues for week 4

- **Run-to-run variance:** the router flipped on one ambiguous question; Claude rounded a money figure once. Needs repeated runs.
- v4 and router-v2 are verified on the tuned set only (held-out-3 deferred).
- An A/B of built-in Citations vs our structured answerer.
- Voyage without a payment method: 3 requests a minute (the cache makes it workable).
