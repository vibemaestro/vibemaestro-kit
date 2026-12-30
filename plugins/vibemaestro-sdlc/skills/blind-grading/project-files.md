# The project's files for a blind grading

One folder, for example `grading/`, with `grading.json`, one rubric per view and `cases/`. Paths in `grading.json` start from that folder.

## A rubric: `<view>.md`

One heading per criterion with its scale, then one line for **every** score. The highest score is always the best. Several views on the same
answers are several rubrics; each is reported by itself.

```markdown
What to know before scoring, if anything: who reads these answers, what they need.

## correct (0-2)
- 0: a statement the reader would act on is wrong
- 1: a slip that changes nothing for the reader
- 2: every statement is right

## covered (0-1, each point)
- 0: the expected point is missing or contradicted
- 1: the expected point is there, in any wording
```

`each point` scores every expected point of a case by itself. A criterion that does not fit every answer says so: `## sourced (0-1, n/a)`, or
`(0-1, each point, n/a)`, and one more line, `- n/a: ` with when it does not apply. Without that the grader must score. **One answer marked n/a leaves its
case out of that criterion for every version**, so that all keep one denominator; the report says how many cases, and how often each version was n/a.
A version that is n/a much more often is a finding of its own, and few cases left show little. A question of yes or no is a scale of 0-1, `0: no, …`, `1: yes, …`.

## The cases: `cases/`

- `<case>.md`: the request, as the maker of the answer got it.
- `<case>.points.md`, optional: the expected points, one `- ` line each, written before the grading. Needed for `each point`.
- `<case>.<any>.png` (or jpg, gif, webp): a picture that belongs to the request.

## The answers

`<outputs>/<version>/<run>/<case>.md`, or `.txt`, or `.patch`; its pictures beside it, `<case>.<any>.png`. Where the text names a picture that way, or as
`<any>.png`, with or without folders (no spaces in them), the sheet shows its neutral name at the same place; every picture is also linked after the text. Every version has the same number of runs, two or
more, and every run has every case. Names hold letters, digits, `-` and `_`.

## `grading.json`

```json
{
  "versions": {"old": "the prompt of last month", "new": "the prompt with worked examples"},
  "baseline": "old",
  "outputs": "outputs",
  "rubrics": {"facts": "facts.md", "accept": "accept.md"},
  "decides": ["accept.yes"],
  "strip": {"(?i)\\bacme-helper\\b": "[ref]", "(?ms)^diff --git a/notes/.*?(?=^diff --git|\\Z)": ""},
  "traces": ["(?i)acme"],
  "per_sheet": 24
}
```

- `versions`: each name with one line about it, shown to the grader only after the marks, when it is asked to guess. Name and line say what was
  changed, never how good the result is: `short`, "the prompt cut to half", not `worse`, "makes more mistakes". Else the grader guesses from the
  faults it has just marked, and that looks like a leak.
- `decides`, optional: the criteria the decision rests on, as `<view>.<criterion>`. The 5 % chance of a false alarm is shared by these alone; the others are
  printed as described, not tested. Without it every criterion is tested.
- `strip`: regular expressions, applied to the answers in this order, each with the plain text that takes its place.
- `traces`: regular expressions that must match nothing in the cleaned answers and the path of the sheets; one match and no sheet is written.
- `per_sheet`, optional: the most answers on one sheet, 24 when unset. All answers to one case stay on one sheet.
