# Is our own model good enough to switch on?

Rule: `studygpt-tutor` goes live only if it is **no worse** than the hosted chain.

## Run it

Serve the model (for Ollama: create or pull `studygpt-tutor`, then it listens on port 11434), keep at least one
hosted key in `backend/.env`, build `training/data/val.jsonl`, then from the repo root:

```
backend/.venv/Scripts/python.exe training/eval.py --own-url http://localhost:11434/v1 --own-model studygpt-tutor --resume training/data/eval_results.jsonl
```

This does not switch anything on in the app. `--limit 10` is a quick smoke test and never says GO.

A full run is a few hundred cases and up to about a thousand hosted calls, so free quotas may run out. With
`--resume`, run it again later and finished cases are skipped. Delete that file after retraining under the same name.

## What is compared

| Cases | From | Passes when |
|---|---|---|
| grounded | `backend/evals/golden_checker.json`, `golden_scope.json` | cites the source, the judge says it answers correctly, the app's checker finds nothing unsupported |
| uncovered | same files | says the sources do not answer it, and does not answer anyway |
| val | 100 rows of `training/data/val.jsonl`, spread over source and language | the judge says it matches the reference answer's facts and behaviour; cites if the reference does |

Every answer must also be non-empty, not cut off, in the question's language (when the app can tell) and free of
LaTeX. Both sides get the same prompt, temperature and length limit. Our model is measured alone: a timeout or
error counts against it, even though the app would fall back.

`golden_study.json` (study-only gate) and `golden_retrieval.json` are not used: our model does neither job.

## Result

| Exit | Meaning |
|---|---|
| 0 GO | at least as many passes as hosted in every case group and every language |
| 1 NO-GO | worse somewhere |
| 2 NOT PROVEN | missing `val.jsonl`, unjudged cases, hosted quota gone, server unreachable, or a partial run |

Only exit 0 allows switching it on.

## Switch it on (after GO)

In `backend/.env`:

```
STUDYGPT_OWN_MODEL_BASE_URL=http://localhost:11434/v1
STUDYGPT_OWN_MODEL_NAME=studygpt-tutor
```

From a container, `localhost` is the container itself: use the server's address (with Docker Desktop,
`host.docker.internal`). Remove either line to switch it off.

- It writes streamed tutor answers only. The hosted models stay in charge of the study-only gate, the answer
  checker (and its rewrite), quizzes, flashcards and summaries, so keep at least one hosted key.
- If it is down, not pulled, silent for `STUDYGPT_LLM_FIRST_TOKEN_TIMEOUT_S` (25 s) or answers with nothing, the
  hosted chain answers. A failure after the first words have appeared cannot fall back: the student is asked to retry.
- Students using their own API key never use it.

## Limits of this comparison

- The judge is a hosted model, not a teacher, and may favour answers like its own. Read the failures it prints.
- `val.jsonl` comes from the same data as the training set, so it favours our model. The `backend/evals` cases do
  not, but they are small and machine-written; a group of a few cases can flip on one answer.
- The cases have short sources. The app sends up to 6 passages of 1500 characters plus history. Ollama silently
  drops the start of a prompt longer than its context window (`num_ctx`), and the OpenAI endpoint cannot raise it:
  set `num_ctx` to at least 8192 in the Modelfile. This eval does not detect it.
- Speed and behaviour under several students at once are not measured.
