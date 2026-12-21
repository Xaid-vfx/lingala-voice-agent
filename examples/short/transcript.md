# Jessica interviews Bill · 1 min 06 s

[Audio](conversation.mp3) · [Original JSON](call.json) · [Turn timings](timing.csv) · [Both calls](../../README.md#sample-calls)

Call `a60fb1078646` · Four caller turns · Lingala and French over WebRTC

Bill’s lines below show the intended meaning of the prerecorded clips. Jessica’s replies use the machine translations from the call record. The text at 00:38 includes words that playback may have cut off.

| Time | Speaker | English |
| --- | --- | --- |
| 00:00 | Jessica | Hello. I want to hear your thoughts about vaccines. You can refuse to answer any question. You can end this conversation at any time. Do you agree to talk with me? |
| 00:14 | Bill | I agree to talk with you and I’m 25. |
| 00:21 | Jessica | What do you think when people are talking about vaccines where you live? |
| 00:26 | Bill | I trust the nurses, but… I had a fever… after a vaccine. |
| 00:38 | Jessica (interrupted) | What did you really notice after getting that vaccine? |
| 00:39 | Bill (interrupts) | No, sorry, it wasn’t me. It was my aunt who had the fever. |
| 00:45 | Jessica | Concerning that issue with your aunt, what made you see that it is an important matter? |
| 00:51 | Bill | That scared me a little. I’d like to end the interview here. |
| 00:59 | Jessica | Thank you very much for your time. Goodbye. |

## What the agent heard

The caller’s second answer contains pauses of 1.65 s and 0.60 s. The agent kept both pauses within the same turn. At **00:39** Bill switched between Lingala and French to correct who had the fever.

| Turn | Caller script | Recognized speech |
| --- | --- | --- |
| 1 | Nandimi kosolola na yo et j’ai vingt-cinq ans. | Nandimi kosolola na yo. Et j'ai 25 ans. |
| 2 | Je fais confiance aux infirmiers, mais… j’ai eu de la fièvre… après un vaccin. | Je fais confiance aux infirmiers. Mais... J'ai eu de la fièvre. Après. Euh, vaccin. |
| 3 | Te, pardon, ezali ngai te. C’était ma tante qui avait de la fièvre. | Pardon. Ezali ngai te. C'était ma tante qui avait de la fièvre. |
| 4 | Yango ebangisaki ngai mwa moke. Nalingi kosukisa lisolo awa. | Yango ebangisaki ngai mwa moke. Nalingi kosukisa lisolo awa. |

## What the record shows

- Bill gave consent and his age in one answer. Both checks passed before the first research question.
- The playback-stop event arrived 831 ms after the correction clip began. Jessica’s next question referred to Bill’s aunt.
- Bill asked to finish on turn 4. Jessica thanked him and the call ended with `caller_requested_stop`. The caller chose to finish before the configured five-minute target.
- The transcript is complete. The findings have `status: partial` because verification kept the correction with evidence from turns 2 and 3 and discarded one other finding.

The median wait from the end of a caller clip to the first received speech was 1.73 s. The server measured 1.62 s from estimated caller silence to outgoing speech. The [timing CSV](timing.csv) reports milliseconds and excludes the greeting. Blank cells indicate that no value was recorded for that measure.

[Full interview and comparison](../current/transcript.md) · [How timings are measured](../../docs/decisions.md#replay-a-prerecorded-caller-over-webrtc)
