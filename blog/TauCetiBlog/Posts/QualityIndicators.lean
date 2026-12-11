import VersoBlog
import TauCetiBlog.Table
open Verso Genre Blog
open TauCetiBlog

#doc (Post) "Simple quality indicators for Lean libraries" =>

%%%
authors := ["Kim Morrison", "Remy Degenne"]
date := {year := 2026, month := 10, day := 28}
%%%

Kim Morrison and Remy Degenne did an audit of a few formalization quality indicators across several Lean libraries. Our purpose was to see if we could quantify the common assumption that Mathlib is a high-quality library, while AI-generated formalizations perhaps less so, and to see if efforts to improve the quality of AI-generated formalizations could be measured.

There are many aspects of quality, and some are captured by mechanical checks like linters, or by community norms like Comparator challenges and formalization.yaml, or more diffuse social factors (is the repository maintained? Are people engaging with it?). We focused on a set of simple questions about individual theorems or files that can be assessed by AI judges. The indicators we used include:

1. does a theorem have hypotheses that could be removed? (not weakened, but completely removed)
1. is a theorem a duplicate or one-line consequence of something in Mathlib?
1. are there parts of proofs that appear several times in a file and could be turned into lemmas?

We evaluated Mathlib, Tau Ceti, Formal Frontier, Lean Pool, Anthropic’s FLT, OpenAI’s mathematical corpus and Axiom’s CFSG proof (with more partial results for the last two).

Edit (2026-11-05): we’ve extended the audits to include Axiom’s Stacks library.

Edit (2026-12-07): we’ve extended the audits to Google DeepMind’s [formal papers](https://github.com/google-deepmind/formal-papers), as two libraries: PaperLib, the shared library (3.0 million theorems), and the formalized papers themselves (25,031 works with 6.4 million theorems between them, in the `formal-papers-<period>` repositories). Both have Opus results on 1,000 theorems each, and Sonnet results on 100 theorems and 100 files each. On unnecessary hypotheses they sit above Mathlib, Tau Ceti and Formal Frontier, level with AxiomMath Stacks, and below the other libraries; they have among the lowest rates of results already in Mathlib. We’ve also added charts of the results. The judgments, and the changes to the pipeline for these libraries, are in [lean-quality-indicators pull request 1](https://github.com/RemyDegenne/lean-quality-indicators/pull/1).

For each of the indicators, we sample randomly theorems (for the first two) or files (for the third one) from the library, and ask an AI judge to answer the question. We then compute the percentage of theorems/files that are flagged by the AI judge, and also report 95% confidence intervals for the true rate. We found that the exact percentages depend on the AI model used (more expensive models report more issues), but that the groups and relative gaps are consistent across models.

The results in the tables below confirm the assumption that Mathlib is high-quality, show that Tau Ceti and Formal Frontier are not far behind on those metrics, and that the other libraries have generally higher percentages of flagged entries (although the OpenAI corpus has a very low rate of Mathlib duplicates). Tau Ceti and Formal Frontier are actively trying to take the lessons learned in Mathlib to guide the AI formalization process, and our takeaway from the results is that those efforts, while not perfect, are paying off.

The indicators we looked at are very partial (they do not measure anything about the quality of definitions, for a start), but they are easy to compute and give a preliminary signal. We would love to turn this into a more systematic audit. We have inference to run the evaluations but little time to further develop the methodology. If you are interested in helping, please reach out to us.

# Results

Note: the OpenAI Math and AxiomMath CFSG results, and the Sonnet results for the DeepMind libraries, have higher uncertainty because of smaller sample sizes. Those results will be updated.

In the charts, whiskers show 95% intervals, and rows marked n = 100 come from 100 theorems or files.

## Unnecessary hypotheses

Sample theorems uniformly at random, and ask whether any of the hypotheses could be removed without changing the statement of the theorem. Assumptions that can be weakened do not count: they need to be entirely removed.

![Bar charts of the share of theorems with an unnecessary hypothesis, by library, for the Opus and Sonnet judges; the numbers are those of the table below.](/static/img/blog/quality-unnecessary-hypotheses.svg)

:::table (label := "Unnecessary hypotheses")
* * Library
  * Opus
  * Sonnet
* * Mathlib
  * 31/1,000 · *3.1%* \[2.2%, 4.4%\]
  * 6/300 · *2.0%* \[0.9%, 4.3%\]
* * Tau Ceti
  * 68/1,000 · *6.8%* \[5.4%, 8.5%\]
  * 12/300 · *4.0%* \[2.3%, 6.9%\]
* * Formal Frontier
  * 34/1,000 · *3.4%* \[2.4%, 4.7%\]
  * 12/300 · *4.0%* \[2.3%, 6.9%\]
* * Lean Pool
  * 150/1,000 · *15.0%* \[12.9%, 17.3%\]
  * 39/300 · *13.0%* \[9.7%, 17.3%\]
* * Anthropic FLT
  * 203/1,000 · *20.3%* \[17.9%, 22.9%\]
  * 52/300 · *17.3%* \[13.5%, 22.0%\]
* * OpenAI Math
  * 17/100 · *17.0%* \[10.9%, 25.5%\]
  * 48/300 · *16.0%* \[12.3%, 20.6%\]
* * AxiomMath CFSG
  * —
  * 70/300 · *23.3%* \[18.9%, 28.4%\]
* * AxiomMath Stacks
  * 103/1,000 · *10.3%* \[8.6%, 12.3%\]
  * —
* * PaperLib (DeepMind)
  * 97/1,000 · *9.7%* \[8.0%, 11.7%\]
  * 8/100 · *8.0%* \[4.1%, 15.0%\]
* * Formal Papers (DeepMind)
  * 128/1,000 · *12.8%* \[10.9%, 15.0%\]
  * 6/100 · *6.0%* \[2.8%, 12.5%\]
:::

Mathlib, Formal Frontier and Tau Ceti have low rates of unnecessary hypotheses, while other libraries have higher rates. With Opus, the two DeepMind libraries are close to AxiomMath Stacks, between those two groups.

## Results already available in Mathlib

Sample theorems uniformly at random, and ask whether the theorem is already in Mathlib, or is a one-line consequence of a theorem in Mathlib.

![Bar charts of the share of theorems whose result Mathlib already has, by library, for the Opus and Sonnet judges; the numbers are those of the table below.](/static/img/blog/quality-mathlib-duplicates.svg)

:::table (label := "Results already available in Mathlib")
* * Library
  * Opus
  * Sonnet
* * Tau Ceti
  * 50/1,000 · *5.0%* \[3.8%, 6.5%\]
  * 35/1,000 · *3.5%* \[2.5%, 4.8%\]
* * Formal Frontier
  * 46/1,000 · *4.6%* \[3.5%, 6.1%\]
  * 45/1,000 · *4.5%* \[3.4%, 6.0%\]
* * Lean Pool
  * 68/1,000 · *6.8%* \[5.4%, 8.5%\]
  * 58/1,000 · *5.8%* \[4.5%, 7.4%\]
* * Anthropic FLT
  * 137/1,000 · *13.7%* \[11.7%, 16.0%\]
  * 118/1,000 · *11.8%* \[9.9%, 13.9%\]
* * OpenAI Math
  * 1/100 · *1.0%* \[0.2%, 5.4%\]
  * 8/300 · *2.7%* \[1.4%, 5.2%\]
* * AxiomMath CFSG
  * —
  * 15/300 · *5.0%* \[3.1%, 8.1%\]
* * AxiomMath Stacks
  * 64/1,000 · *6.4%* \[5.0%, 8.1%\]
  * —
* * PaperLib (DeepMind)
  * 47/1,000 · *4.7%* \[3.6%, 6.2%\]
  * 3/100 · *3.0%* \[1.0%, 8.5%\]
* * Formal Papers (DeepMind)
  * 38/1,000 · *3.8%* \[2.8%, 5.2%\]
  * 3/100 · *3.0%* \[1.0%, 8.5%\]
:::

OpenAI Math did a very good job of avoiding duplicates with Mathlib, while Anthropic FLT has a notably high rate of duplicates which seems mostly due to a frequent use of abbreviations for special cases of Mathlib declarations, about which lemmas are then re-proven. The other libraries, including both DeepMind libraries, are in between; almost all of the DeepMind flags are special cases of a Mathlib result rather than restatements of one.

## Repeated proof machinery in a file

Sample files uniformly at random, and ask whether there are parts of proofs that appear several times in the file and could be turned into lemmas.

![Bar charts of the share of files with repeated proof machinery, and of findings per 1,000 lines, by library, for the Sonnet judge; the numbers are those of the table below.](/static/img/blog/quality-repeated-machinery.svg)

:::table (label := "Repeated proof machinery in a file")
* * Library
  * Files with a finding (Sonnet)
  * Findings per 1,000 lines (Sonnet)
* * Mathlib
  * 60/372 · *16.1%* \[12.7%, 20.2%\]
  * *0.82* \[0.63, 1.00\]
* * Tau Ceti
  * 64/372 · *17.2%* \[13.7%, 21.4%\]
  * *1.11* \[0.85, 1.38\]
* * Formal Frontier
  * 128/372 · *34.4%* \[29.8%, 39.4%\]
  * *2.10* \[1.83, 2.40\]
* * Lean Pool
  * 180/372 · *48.4%* \[43.4%, 53.5%\]
  * *1.93* \[1.59, 2.33\]
* * Anthropic FLT
  * 189/372 · *50.8%* \[45.7%, 55.9%\]
  * *2.27* \[2.06, 2.50\]
* * OpenAI Math
  * 154/372 · *41.4%* \[36.5%, 46.5%\]
  * *2.96* \[2.49, 3.51\]
* * AxiomMath CFSG
  * 162/300 · *54.0%* \[48.3%, 59.6%\]
  * *3.48* \[3.15, 3.83\]
* * AxiomMath Stacks
  * 118/372 · *31.7%* \[27.2%, 36.6%\]
  * —
* * PaperLib (DeepMind)
  * 89/100 · *89.0%* \[81.4%, 93.7%\]
  * *2.11* \[1.88, 2.34\]
* * Formal Papers (DeepMind)
  * 95/100 · *95.0%* \[88.8%, 97.8%\]
  * *2.43* \[2.22, 2.63\]
:::

Mathlib and Tau Ceti have the lowest duplication rates, AxiomMath Stacks and Formal Frontier are in the middle, and the other libraries have higher rates.

The share of files with a finding grows with file length, and the DeepMind files are about five times longer than those of the other libraries (median lengths of 981 lines for PaperLib and 879 for the papers, against 95 to 229 lines for the other libraries whose file data we have); in every library, nearly all files of 1,000 lines or more are flagged. So for the DeepMind libraries the per-file rate mostly measures file length. Counted per 1,000 lines (with bootstrap 95% intervals over files, and for AxiomMath CFSG over all 372 files judged), both sit with Formal Frontier, Anthropic FLT and Lean Pool, well above Mathlib and Tau Ceti and below OpenAI Math and AxiomMath CFSG.

We started testing other models, and did a few second passes to check the flags, but lots of work remains. All the results, prompts and other details are available in the [lean-quality-indicators repository](https://github.com/RemyDegenne/lean-quality-indicators).

