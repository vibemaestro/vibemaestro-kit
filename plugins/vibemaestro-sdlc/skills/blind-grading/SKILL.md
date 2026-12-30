---
name: blind-grading
description: "Use when: two or more versions of something an AI makes (a prompt, a model, a skill, an agent, with and without a tool) must be compared by quality, or a person asks which one is better. Makes shuffled sheets without names from the project's rubric, has blind-grader score them, checks the marks, and reports a clear difference or none. Not for code review or design review."
---

# Blind grading

**What a command can check, a command checks.** A test that passes, a file that exists, a number that equals another: write that command, run it
on every answer, and leave it out of the rubric. Grade only what is left.

The project owns the rubric, the cases and the answers; their shape is in `${CLAUDE_PLUGIN_ROOT}/skills/blind-grading/project-files.md`.
The four scripts, `<scripts>` below, are in the folder of `${CLAUDE_PLUGIN_ROOT}/skills/blind-grading/scripts/sheets.py`; they need
Python 3 alone and send nothing anywhere.

## 1. Before the round

- Write the rubric, the expected points and `decides` (the few criteria the decision rests on) **before anyone has read the answers**. The fewer
  criteria decide, the smaller a difference the round can show.
- At least two runs of every version on the same cases, the baseline made and graded again in every round. Scores of two rounds are never
  compared: other graders are strict in another way.
- What the reader sees as a drawing goes in as a picture, not as its source.
- `python3 <scripts>/sheets.py grading/grading.json` refuses and names all that is missing: a score without a description, an answer that has
  to be made again. Then it prints the graders, answers and marks of the round, the rule for a clear difference, and how many cases that rule
  needs. **Tell the person the size before you spend it.**
- **Read its list of words that only one version uses.** A path, a tool's name, a date, a turn of phrase that tells the side goes into `strip`, and
  into `traces` so that it can never slip through again. What `strip` puts in its place is itself a trace when only one version had it.

## 2. A small round, then the full one

`python3 <scripts>/sheets.py grading/grading.json --cases 4 --out <folder> --key <file>`: a new folder with a neutral path (the grader sees it), for
example from `mktemp -d`, and the key elsewhere. It tries the rubric, the blinding and the cost; it decides nothing. Read a few marks yourself, repair the
rubric, then make the full round, with new sheets, without `--cases`.

## 3. Grade

- One agent `vibemaestro-sdlc:blind-grader` per sheet, on `agents.review_model`, all at once. The prompt is the path of the sheet and nothing
  else: not the aim, not the versions, not the key. Never grade a sheet yourself, you know too much.
- Check each grader's own transcript, so that nobody retypes a mark: `python3 <scripts>/marks.py <key> <transcript>`. It is the output file that is
  named when a grader starts in the background, or its own `.jsonl` file under the folder beside this session's transcript. Marks as plain text in a
  file work too, but then nothing shows what the grader opened.
- It refuses a missing mark, a score outside the scale, a low score that names no fault, a picture that was not opened and a file that should not have
  been. Send its lines back to the same grader and check again; where it asks for a fresh grader, start one.
- Once the marks are accepted it prints the question which version made which answer. Send that to the same grader, as it stands,
  then run `marks.py` once more: it says how many guesses it could read.

## 4. Report

`python3 <scripts>/report.py <key> <transcript>...`, one per sheet. Pass on, with their denominators:

- **the blinding:** guesses right against chance. The 5 % of its test is approximate, since guesses about one case
  hang together. Far from chance has two readings, and the graders' reasons decide which: a trace (a name, a form, a turn of phrase)
  gave the versions away, then the round was not blind: say so first, clean it and grade again; or the reasons name only faults the
  grader had marked, then the versions differ in quality and nothing leaked. Say which one you read, and from what.
- **each criterion by itself:** `CLEAR DIFFERENCE` or `no clear difference`. The second is a normal result: say that the round did not show a difference,
  never that there is none, and do not repeat rounds until one comes out clear: each has its own chance of a false alarm. `described, not tested` carries no conclusion.
- **a criterion where every version is near the top** no longer tells them apart: sharpen it or drop it before the next round.
- **a person's marks.** Give a person the folder of the same sheets; they write the same lines into a text file, for as many answers as they like; a line in another form
  is refused, not skipped.
  `report.py … --person <file>...` prints how often they agree with the grader. Marks from anywhere else, such as earlier graders, go in with
  `--other <name> <file>...`; only `--person` lets the report say that a person graded. `agree.py <key> <file>... --against <file>...` compares any two
  sets of a round. Until a person graded, say that agreement with a person was not measured.
- **cases left out as n/a:** how many, and whether one version was n/a more often than the other.

The report quotes the answers in its reasons and differences. `--counts`, on `report.py` and `agree.py`, prints numbers alone, for a reader who may not see the answers.

## What holds, and by what

- **By its tool list** (`Read` alone): it changes nothing, runs nothing, sends nothing out.
- **Checked afterwards, from the transcript:** it opened its sheets and pictures and no other file.
- **By words alone:** that it does not weigh who made an answer before it is asked. It also gets what your session gives everyone it starts, such as
  the project's `CLAUDE.md`: when that text names what is being compared, run the round from another folder.
- **Not known:** whether the grader favours answers of its own model family. A person's sample is the only check.
