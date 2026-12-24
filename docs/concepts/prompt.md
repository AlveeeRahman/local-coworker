# What the model is told

Before a model reads your first message, it reads instructions: who it is, how to work, which tools and skills there are. On a cloud model that text costs little. On your own graphics card it is read again in every new chat and by every worker, and a small model has to weigh every contradiction in it. So Local Coworker keeps it short, says each thing once, and lets the program enforce what a program can enforce.

## How long it is

In characters. The main chat was measured on a fresh install with 76 skills, the worker on one with 92:

| | Hermes's own prompt | Local Coworker's |
|---|---|---|
| Main chat: instructions, skill list and the text plugins add | 28,900 | 16,800 |
| Main chat: tool descriptions | 30,700 | 30,700 |
| Worker: instructions and the text plugins add | 22,900 | 4,000 |
| Worker: tool descriptions | 23,300 | 19,500 |

## What changed

- **Four blocks became one.** Hermes adds "Finishing the job", "Parallel tool calls", "Tool-use enforcement" and "Execution discipline" for many model families. They overlap: three of them say to keep going until the job is done. Local Coworker sends eleven short rules instead. One is new: a file that is locked stays locked. The model says so instead of unlocking it or trying `sudo`.
- **A skill is loaded when it fits.** Hermes's introduction to the skill list says to load a skill "even if you think you could handle the task". Ours says to load the single best match when the request names one or needs what it covers, and none for a question the model can answer.
- **No skill is loaded in full into every chat.** Name the ones you do want in `bin/.launch-skills`.
- **A worker gets what a worker can use.** No skill list, no advice to ask you, nothing about setting up Hermes. When a worker needs a skill, the main model names it.
- **Plugins speak when asked.** Ponytail adds its rules only to a chat where you ask for it. Superpowers adds no opening text; its skills are listed and load as before. Text that a plugin adds to your message is marked as not written by you, and what you ask for goes first.

## What the program does instead

A rule in a prompt is a request. Where the program can see that something went wrong, it says so at that moment, in the result the model is reading:

| When | Hermes now |
|---|---|
| Three of the last six calls were searches that found nothing | Says so, names the lines that were not read yet and how to read them. Counts `grep` in the terminal too |
| Every match is in a file the task does not name | Says which file the matches are in and gives the path of the right one |
| A search finds nothing | Says that this proves nothing, and names the PDF and Office files it could not look into |
| A worker is asked to send a long file back | Refuses the task, since the answer would be cut, and says what to ask for |
| The main model leaves a worker's answer format empty | Ignores it. Before, a right answer was turned down and asked for again |
| A model asks again for a part of a file it already has | Names the next line it has not read. After ten refused calls in a row the attempt ends |
| A model reads the start and the end of a file, but not the middle | Names the lines it skipped, so that it does not answer for the whole file |
| A model writes one endless search pattern | Cuts the reply and asks for a short one |
| A saved web page is opened again | Marks it as data, not instructions |

## How it was measured

On one computer (RTX 4000 Ada 20 GiB), in December 2026, with Hermes 1.0.4. These are small samples: they show that the short prompt does no harm here and helps in places, not by how much it would help you.

**Fifteen everyday tasks** with an answer a script can check: fix a failing test, rename a function in four files, count and add up, notice that a file is missing or that the question assumes something false, answer in German, find a rule that is worded differently from the question.

| Model | Runs of each task | Short prompt | Hermes's own |
|---|---|---|---|
| Qwen4 35B-A3B | 2 | 30 of 30 | 28 of 30 |
| Qwen3.5 9B | 1 | 12 of 15 | 11 of 15 |

The script marked three right answers as wrong because of their wording or a file name; they were read and counted as right. Both prompts ran with the program's hints from the table above. On Qwen4 the two misses were the same task: with Hermes's own prompt the model said twice that a rule on line 1,400 did not exist.

**Four loosely worded jobs for four workers each**, every answer one odd sentence in a 2,400-line file: 9 of 16 right before these changes, 14 of 16 with the program's hints, 45 of 48 over three runs with the short prompt as well (the third run had one job swapped for another). The 9B workers themselves still miss such sentences. Often the main model found them when it checked their answers.

## Change it

In `config.yaml`:

```yaml
agent:
  prompt_style: full        # Hermes's own prompt
plugins:
  entries:
    superpowers:
      chat_text: all        # all, main (your chats, not workers) or off
```

Your own standing instructions go into `SOUL.md`. `/context` shows how much of the window each part takes.
