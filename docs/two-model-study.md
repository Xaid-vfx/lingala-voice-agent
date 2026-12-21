# Can Bill acknowledge an answer while a second model writes the question?

[Design decision](decisions.md#one-model-writes-the-spoken-follow-up) · [Compare pause lengths](#pause-between-the-two-phrases) · [Full interview review](follow-up-review.md)

**I kept one model for Bill’s spoken reply.** A short acknowledgment could fill the wait when the question arrived at just the right time. In practice, the question sometimes arrived first. Other times Bill would finish acknowledging the caller and still have a long pause ahead. The acknowledgment also changed what some replies meant.

## Why I tried two models

One caller corrected a date. Here are the approximate English translations from case 3.

> **Caller** · Sorry, it was Thursday. Wednesday was actually the day I called them.
>
> **Gemini 3.1 Flash-Lite, minimal** · Why did you choose Thursday for that vaccine?
>
> **Gemini 3.5 Flash-Lite, low** · What happened when you called them?

The first question assumes the caller chose the date. The second invites a story about something the caller actually did. The first took 497 ms to write and the second took 1,870 ms. Could Bill use that extra time to signal that he was listening?

I gave two writers the same history and started them together. The fast writer acknowledged the answer. The other wrote the follow-up. Bill would speak both parts in the same ElevenLabs voice. I measured when each piece of text was ready, then tested how the delay between them sounded.

## Trial 1. Let the acknowledgment refer to the answer

I wrote 16 fictional Lingala/French exchanges that included corrections, refusals, unfinished thoughts and unclear speech. I rotated the order of three runs per case on the Gemini Developer API.

| Run | Completed | Median time to usable text |
| --- | ---: | ---: |
| 3.1 Flash-Lite minimal, question alone | 16/16 | 819 ms |
| 3.5 Flash-Lite low, question alone | 14/16 | 3,367 ms |
| Both in parallel, 3.1 acknowledgment and 3.5 question | 9/16 pairs | 1,592 ms for the acknowledgment and 4,951 ms for the question |

Four turns produced only an acknowledgment. Three produced only a question. The parallel medians include all 13 successful acknowledgments and 12 successful questions respectively. An earlier 3.8 Flash pilot missed a 12-second deadline on all four requests across two cases, so I stopped that comparison.

On the nine complete pairs, the reviewer rated **9/9** questions useful in isolation and **4/9** useful with the acknowledgment attached. Case 7 illustrates the problem. The caller’s words were garbled. One writer produced “Olobi bazali kotela yango” (roughly, “You say they are ripening it”). The other asked “Okoki koloba lisusu?” (“Can you say that again?”). Bill would have claimed to understand something he needed clarified.

## Trial 2. Limit the acknowledgment to a listening cue

I asked 3.1 Flash-Lite on minimal thinking for one to three words, with no paraphrase, advice, facts or agreement. The question writer had to ask one short, open question and skip any introduction. I ran both candidate question writers alongside the same cue request so I could compare them on identical inputs.

| Text requested | Returned | Median | 90th percentile | Useful alone | Useful with cue |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.1 minimal, original question from trial 1 | 16/16 | 819 ms | 3,779 ms | 10/15 | N/A |
| 3.1 minimal, cue only | 15/16 | 876 ms | 3,352 ms | N/A | N/A |
| 3.1 low, question via Developer API | 15/16 | 1,378 ms | 6,207 ms | 12/15 | 9/15 |
| 3.5 low, question via Vertex in Mumbai | 16/16 | 2,096 ms | 4,701 ms | 10/15 | 6/15 |

The reviewer scored the same 15 cases across columns. In case 9 both new 3.1 requests hit a rate limit. For each paired score I put the cue in front of the **exact same question**. Ten of 15 cues were “Ya solo.” Depending on delivery, that can sound like agreement. Even a neutral-sounding phrase can become distracting when it repeats.

## When could Bill start speaking?

I allowed a hypothetical 670 ms of [drafting during the caller’s pause](decisions.md#draft-during-the-pause-and-confirm-before-speaking). In the Thursday example the cue was ready at 640 ms. Bill would have to wait until 670 ms for the caller’s turn to end. The question was ready at 1,870 ms, leaving 1,200 ms for the cue to fill.

For each complete pair I subtracted the later of 670 ms and the cue’s arrival from the question’s arrival. Here’s what happened with the 3.5 question.

| Question readiness relative to the cue | Turns | What it meant for Bill |
| --- | ---: | --- |
| Question already ready | 5/15 | Bill could ask it immediately. Playing a cue first would postpone it. |
| Question up to 1.3 seconds later | 2/15 | The cue might cover the wait. |
| Question more than 1.3 seconds later | 8/15 | Bill could finish the cue before the question audio arrived. |

I also tried skipping cues that arrived after one second or when the question was already ready. That left eight opportunities. Six still had more than 1.3 seconds between the texts. The next test shows why that interval mattered.

## Pause between the two phrases

I measured the gap between a listening cue and a question in three examples. In one, Bill said “Eeeh. Eloko nini sage-femme alobaki mpo na mangwele?” (roughly, “Mm-hm. What did the midwife say about vaccines?”). The wording stayed the same across all four timing conditions for each example.

| What I sent to ElevenLabs | Midwife | Evening visit | Cousin | Median pause |
| --- | ---: | ---: | ---: | ---: |
| Both phrases together | 500 ms | 500 ms | 520 ms | **500 ms** |
| Cue at 0.7 s, question at 2.0 s | 520 ms | 540 ms | 600 ms | **540 ms** |
| Cue at 0.7 s, question at 2.5 s | 980 ms | 1,140 ms | 1,020 ms | **1,020 ms** |
| Same audio as version three, playback held back 450 ms | 520 ms | 700 ms | 580 ms | **580 ms** |

Buffering moved the silence. The last version sounds more connected because the caller waits an extra 450 ms before hearing Bill. Sending both phrases together gives a reference for the natural pause at punctuation, but requires waiting for the question first.

## What the evidence supports

- **Text timing** starts when the requests launch and ends at the first usable sentence or completed short reply. Timings include successful responses only. The route, provider load and number of simultaneous requests varied. These runs can’t isolate a model speed difference.
- **Review** used Gemini 3.8 Flash on low thinking. It saw shuffled text without model names or times. A 4 or 5 out of 5 meant a relevant, neutral follow-up that invited new information or appropriately asked for clarification. The same baseline scored 12/16 and 11/16 in different groups. No fluent listener verified the translations or rated delivery.
- **Audio** used the first three distinct cues with short, complete questions. I controlled the text arrival times and recorded real ElevenLabs Dialogue audio packets. Each rendition used one voice context. For split input I flushed the cue and sent the question as a continuation. I reconstructed 24 kHz playback with 60 ms of initial buffering and measured silence between voiced 20 ms frames. Each example starts at the first text submission. The [WebRTC call timings](follow-up-review.md#what-the-caller-waited-for) measure a separate experiment.

I would reconsider the design if fluent listeners preferred the combined reply and the question itself still started promptly on slow turns. I’d also test a caller correcting Bill mid-cue. Both requests and any queued audio would need to stop together so the old question could never follow the correction.
