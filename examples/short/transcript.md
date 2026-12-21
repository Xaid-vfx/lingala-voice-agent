# Jessica interviews Bill · 1 min 06 s

> **[Open the original call record (JSON)](call.json)** · [Raw JSON](https://raw.githubusercontent.com/Xaid-vfx/lingala-voice-agent/main/examples/short/call.json) · Call `a60fb1078646`
>
> Bill interrupts to clarify that his aunt had the fever. [See the evidence from turns 2 and 3 in the JSON](call.json#L277-L294).

[Listen to the call](conversation.mp3) · [Turn timings](timing.csv) · [What the agent heard](#what-the-agent-heard) · [Both calls](../../README.md#sample-calls)

Bill is the prerecorded caller. The English column gives the intended meaning of Bill’s script and a machine translation of Jessica’s replies. The table shows the full question that Bill interrupted.

| Time | Speaker | Lingala / French | English |
| --- | --- | --- | --- |
| 00:00.5 | Jessica | Mbote. Nalingi koyoka makanisi na yo na ntina ya mangwele. Okoki koboya koyanola na motuna nyonso. Okoki kosukisa lisolo oyo ntango nyonso. Ondimi kosolola na ngai? | Hello. I want to hear your thoughts about vaccines. You can refuse to answer any question. You can end this conversation at any time. Do you agree to talk with me? |
| 00:14.5 | Bill<br>Turn 1 | Nandimi kosolola na yo et j’ai vingt-cinq ans. | I agree to talk with you and I’m 25. |
| 00:21.6 | Jessica | Omonaka nini ntango bato bazali kolobela mangwele na esika ofandi? | What do you think when people are talking about vaccines where you live? |
| 00:26.9 | Bill<br>Turn 2 | Je fais confiance aux infirmiers, mais… j’ai eu de la fièvre… après un vaccin. | I trust the nurses, but… I had a fever… after a vaccine. |
| 00:38.4 | Jessica<br>**interrupted** | Omonaki nini mpenza nsima ya kozwa mangwele yango? | What did you really notice after getting that vaccine? |
| 00:39.1 | Bill<br>Turn 3 · **interrupts** | Te, pardon, ezali ngai te. C’était ma tante qui avait de la fièvre. | No, sorry, it wasn’t me. It was my aunt who had the fever. |
| 00:45.6 | Jessica | Mpo na likambo yango ya tante na yo, nini esalaki ete omona ete ezali likambo ya ntina? | Concerning that issue with your aunt, what made you see that it is an important matter? |
| 00:51.9 | Bill<br>Turn 4 | Yango ebangisaki ngai mwa moke. Nalingi kosukisa lisolo awa. | That scared me a little. I’d like to end the interview here. |
| 00:59.9 | Jessica | Matondi mingi mpo na ntango na yo. Tikala malamu. | Thank you very much for your time. Goodbye. |

## What the agent heard

The [original JSON](call.json) preserves the speech recognizer’s transcript and its machine translation. Compare each turn with Bill’s script above.

| Turn | Recognized Lingala / French | English from the call record |
| --- | --- | --- |
| 1 | Nandimi kosolola na yo. Et j'ai 25 ans. | I agree to talk with you. And I am 25 years old. |
| 2 | Je fais confiance aux infirmiers. Mais... J'ai eu de la fièvre. Après. Euh, vaccin. | I trust the nurses. But... I had a fever. After. Uh, vaccine. |
| 3 | Pardon. Ezali ngai te. C'était ma tante qui avait de la fièvre. | Sorry. It was not me. It was my aunt who had a fever. |
| 4 | Yango ebangisaki ngai mwa moke. Nalingi kosukisa lisolo awa. | That scared me a little bit. I want to end the conversation here. |

## What the record shows

The caller’s second answer contains pauses of 1.65 s and 0.60 s. The agent kept both pauses within the same turn. At **00:39.1** Bill switched between Lingala and French to correct who had the fever.

- Bill gave consent and his age in one answer. Both checks passed before the first research question.
- The playback-stop event arrived 831 ms after the correction clip began. Jessica’s next question referred to Bill’s aunt.
- Bill asked to finish on turn 4. Jessica thanked him and the call ended with `caller_requested_stop`. The caller chose to finish before the configured five-minute target.
- The transcript is complete. The findings have `status: partial` because verification kept the correction with evidence from turns 2 and 3 and discarded one other finding.

The median wait from the end of a caller clip to the first received speech was 1.73 s. The server measured 1.62 s from estimated caller silence to outgoing speech. The [timing CSV](timing.csv) reports milliseconds and excludes the greeting. Blank cells indicate that no value was recorded for that measure.

[Full interview and comparison](../current/transcript.md) · [How timings are measured](../../docs/decisions.md#replay-a-prerecorded-caller-over-webrtc)
