# Bill interviews Jessica · 2 min 22 s

> **[Open the original call record (JSON)](call.json)** · [Raw JSON](https://raw.githubusercontent.com/Xaid-vfx/lingala-voice-agent/main/examples/current/call.json) · Call `8c33ae4cf5a9`
>
> Jessica interrupts to clarify that her aunt had the fever. [See the evidence from turns 3 and 4 in the JSON](call.json#L569-L586).

[Listen to the call](conversation.mp3) · [Turn timings](timing.csv) · [What the agent heard](#what-the-agent-heard) · [Both calls](../../README.md#sample-calls)

Jessica is the prerecorded caller. The English column gives the intended meaning of Jessica’s script and a machine translation of Bill’s replies. The table shows the full question that Jessica interrupted.

| Time | Speaker | Lingala / French | English |
| --- | --- | --- | --- |
| 00:00.7 | Bill | Mbote. Nalingi koyoka makanisi na yo na ntina ya mangwele. Okoki koboya koyanola na motuna nyonso. Okoki kosukisa lisolo oyo ntango nyonso. Ondimi kosolola na ngai? | Hello. I want to hear your thoughts about vaccines. You can refuse to answer any question. You can end this conversation at any time. Do you agree to talk with me? |
| 00:14.8 | Jessica<br>Turn 1 | Nandimi kosolola na yo et j’ai vingt-cinq ans. | I agree to talk with you and I am twenty-five years old. |
| 00:20.0 | Bill | Melesi mingi, mpe ozali na makanisi nini na ntina ya mangwele? | Thank you very much, and what are your thoughts on vaccines? |
| 00:25.2 | Jessica<br>Turn 2 | Nabangaka ba effets secondaires ya mangwele. | I worry about the side effects of vaccines. |
| 00:29.6 | Bill | Bato mosusu babangaka ba effets secondaires, kasi yo omonaka nini ezali likambo ya liboso oyo esengeli kobangama? | Some people are afraid of side effects, but what do you see as the primary thing to be feared? |
| 00:37.6 | Jessica<br>Turn 3 | J'ai eu de la fièvre après un vaccin. | I had a fever after a vaccine. |
| 00:42.1 | Bill<br>**interrupted** | Ndenge nini likambo yango ya fièvre esalaki yo na ntango wana? | How did that fever issue affect you at that time? |
| 00:42.6 | Jessica<br>Turn 4 · **interrupts** | Te, ezali ngai te. C’était ma tante qui avait de la fièvre. | No, it wasn’t me. It was my aunt who had the fever. |
| 00:48.2 | Bill | Ndenge nini likambo yango ya tante na yo etindaki yo okanisa na ntina ya mangwele? | How did that matter of your aunt prompt you to think about vaccines? |
| 00:54.1 | Jessica<br>Turn 5 | Nalingaka bayano na ngai malamu, pasi te, po nayeba soki nakoki kolata mangwele to te. | I like good answers for me without difficulty, so I can know if I should take the vaccine or not. |
| 01:01.9 | Bill | Nazali koyoka te, okoki koloba lisusu malamu mpo nayoka yo? | I am not hearing, can you speak well again so that I hear you? |
| 01:07.2 | Jessica<br>Turn 6 | Je fais confiance aux infirmiers, mais… Lopitalo ezali mosika. | I trust nurses, but the hospital is far away. |
| 01:14.8 | Bill | Mpo na yo, ezali nde mosika ya lopitalo nde ezali kopekisa yo kozwa mangwele? | For you, is it the distance to the hospital that is preventing you from getting the vaccine? |
| 01:20.7 | Jessica<br>Turn 7 | Je fais confiance aux infirmiers, kasi nasengeli kozwa ba bus mibale mpo na kokende na centre de santé. | I trust the nurses, but I have to take two buses to reach the health center. |
| 01:30.0 | Bill | Mpo na yo, kozwa ba bus mibale mpo na kokende na centre de santé ezali likambo ya ndenge nini na ntina ya mokano na yo ya kozwa mangwele? | For you, how is taking two buses to go to the health center related to your decision to get vaccinated? |
| 01:39.9 | Jessica<br>Turn 8 | Nazali kobanga te, mais le centre ferme avant la fin de mon travail. | I am not afraid, but the center closes before I finish work. |
| 01:46.7 | Bill | Ntango centre efungwaka liboso osilisa mosala, nini ekoki kosalisa yo mpo ozwa mangwele? | When the center opens before you finish work, what can help you to get vaccinated? |
| 01:54.0 | Jessica<br>Turn 9 | Nalingi kaka koyoka malamu soki mangwele ezali pona bana na ngai, tango ya kosolola ezali na ntina mingi. | I just want to clearly hear if the vaccine is for my children, having time to talk matters most. |
| 02:05.7 | Bill | Olingi koyeba soki mangwele ezali mpe mpo na bana na yo? | Do you want to know if the vaccine is also for your children? |
| 02:10.1 | Jessica<br>Turn 10 | Nalingi kosukisa lisolo awa. Matondi mingi. | I want to end the conversation here. Thank you very much. |
| 02:16.5 | Bill | Matondi mingi mpo na ntango na yo. Tikala malamu. | Thank you very much for your time. Goodbye. |

## What the agent heard

The [original JSON](call.json) preserves the speech recognizer’s transcript and its machine translation. Compare each turn with Jessica’s script above.

| Turn | Recognized Lingala / French | English from the call record |
| --- | --- | --- |
| 1 | Nandimi kosolola na yo et j'ai 25 ans. | I agree to talk to you and I am 25 years old. |
| 2 | Na bongaka ba effets secondaires ya mangwele ? | [UNCERTAIN] [Fallback model gemini-3.1-flash-lite; verify] Do I prepare the side effects of the vaccine? |
| 3 | J'ai eu de la fièvre après... Après un vaccin. | I had a fever after... After a vaccine. |
| 4 | Té, ezalinga ete. C'était ma tante qui avait de la fièvre. | No, it was like that. It was my aunt who had a fever. |
| 5 | Nalingaka bayanu na ngai malamu. Pasité. Ponai basoki na kokikola ta mangwele tote. | I loved my bayanu well. Pastor. Therefore, they insulted us so that we wouldn't vaccinate at all. |
| 6 | Je fais confiance aux infirmiers, mais... Lopitalo, esa li mosika. | I trust the nurses, but... The hospital is far. |
| 7 | Je fais confiance aux infirmiers. Kasi nasengeli kozwaba bus miba lempo na kokende na centre de santé. | I trust the nurses. But I had to take two buses late to go to the health center. |
| 8 | Nazaliko bangate. Mais le centre ferme avant la fin de mon travail. | I am calling them. But the center closes before the end of my work. |
| 9 | Nalingi kakoyoka. Malamu soki, mangwele ezali pona bana na ngai. Tango yakosolola. Ezali nanti na mingi. | I just want to listen. It is good if the vaccine is for my children. Time to talk. There is even too much. |
| 10 | Na lingi kosukisa lisolo awa. Matondi mingi. | I want to end the conversation here. Thank you very much. |

## What the record shows

- On turn 4, Jessica interrupts Bill to explain that her aunt had the fever. Bill’s next question uses *tante na yo* (your aunt).
- On turn 5, Jessica wanted clear answers. The transcript is garbled and Bill asks her to repeat. The prerecorded caller continues with the next clip.
- On turn 8, recognition preserves *le centre ferme* (the centre closes). Bill asks about opening instead. The [written finding](call.json#L602-L620) still captures the conflict with working hours.

The findings cite the automatic transcript. A recognition error can survive a quotation check. Listen to turn 9 before drawing conclusions about Jessica’s views on vaccinating her children.

## Interviewer comparison

The [timing CSV](timing.csv) includes this recording (`8c33ae4cf5a9`) and a baseline (`7d0fb2b3ad4f`). Both runs used the same ten caller clips and generated the research questions live. [Read the evaluation](../../docs/follow-up-review.md).

<details>
<summary>Compare the English follow-ups and wait times</summary>

The interviewer columns show machine translations. Wait times run from the end of the caller clip to the first received speech. The greeting and goodbye use fixed wording.

| Turn | Caller’s intended meaning | Baseline interviewer | This recording |
| --- | --- | --- | --- |
| Start | Phone connected | Hello. I want to hear your thoughts about vaccines. You can refuse to answer any question. You can end this conversation at any time. Do you agree to talk with me? | Hello. I want to hear your thoughts about vaccines. You can refuse to answer any question. You can end this conversation at any time. Do you agree to talk with me? |
| 1 | I agree to talk with you and I am twenty-five years old. | What is your opinion on vaccines?<br>3943 ms | Thank you very much, and what are your thoughts on vaccines?<br>2440 ms |
| 2 | I worry about the side effects of vaccines. | How, what bad things do you see or hear about vaccines?<br>4042 ms | Some people are afraid of side effects, but what do you see as the primary thing to be feared?<br>1865 ms |
| 3 | I had a fever after a vaccine. | What do you think about getting vaccinated again after having a fever with doubts?<br>3344 ms | How did that fever issue affect you at that time?<br>1826 ms |
| 4 | No, it wasn’t me. It was my aunt who had the fever. | Why does that threat matter bother you?<br>3079 ms | How did that matter of your aunt prompt you to think about vaccines?<br>1820 ms |
| 5 | I like good answers for me without difficulty, so I can know if I should take the vaccine or not. | What method did you choose to protect your children if you are refusing vaccines?<br>1885 ms | I am not hearing, can you speak well again so that I hear you?<br>1803 ms |
| 6 | I trust nurses, but the hospital is far away. | How far is the hospital lying to you?<br>1740 ms | For you, is it the distance to the hospital that is preventing you from getting the vaccine?<br>1622 ms |
| 7 | I trust the nurses, but I have to take two buses to reach the health center. | How is taking two buses changing your mind about going to get vaccinated?<br>2180 ms | For you, how is taking two buses to go to the health center related to your decision to get vaccinated?<br>1879 ms |
| 8 | I am not afraid, but the center closes before I finish work. | How do you like to finish work matters so you can go?<br>2321 ms | When the center opens before you finish work, what can help you to get vaccinated?<br>1659 ms |
| 9 | I just want to clearly hear if the vaccine is for my children, having time to talk matters most. | How would you like vaccination sites to operate so they can help you during your work hours?<br>1823 ms | Do you want to know if the vaccine is also for your children?<br>1942 ms |
| 10 | I want to end the conversation here. Thank you very much. | Thank you very much for your time. Goodbye.<br>1660 ms | Thank you very much for your time. Goodbye.<br>1678 ms |

</details>

<details>
<summary>Compare speech recognition against the recorded script</summary>

| Turn | Recorded script | Baseline recognition | This recording |
| --- | --- | --- | --- |
| 1 | Nandimi kosolola na yo et j’ai vingt-cinq ans. | Nandimi kosolola na yo, et j'ai 25 ans. | Nandimi kosolola na yo et j'ai 25 ans. |
| 2 | Nabangaka ba effets secondaires ya mangwele. | Na banga kaba effets secondaires ya mangwele ? | Na bongaka ba effets secondaires ya mangwele ? |
| 3 | J'ai eu de la fièvre après un vaccin. | J'ai eu de la fièvre après... Après un vaccin. | J'ai eu de la fièvre après... Après un vaccin. |
| 4 | Te, ezali ngai te. C’était ma tante qui avait de la fièvre. | Té, ezali nga ete. C'était ma tante qui avait de la fièvre. | Té, ezalinga ete. C'était ma tante qui avait de la fièvre. |
| 5 | Nalingaka bayano na ngai malamu, pasi te, po nayeba soki nakoki kolata mangwele to te. | Nalingaka bayana na ngai malamu. Pas cité. Pona ye basoki na kokikolata mangwele tote. | Nalingaka bayanu na ngai malamu. Pasité. Ponai basoki na kokikola ta mangwele tote. |
| 6 | Je fais confiance aux infirmiers, mais… Lopitalo ezali mosika. | Je fais confiance aux infirmiers, mais... Lopitalo, esa li mosika. | Je fais confiance aux infirmiers, mais... Lopitalo, esa li mosika. |
| 7 | Je fais confiance aux infirmiers, kasi nasengeli kozwa ba bus mibale mpo na kokende na centre de santé. | Je fais confiance aux infirmiers. Kasi nasengeli kozwaba bus miba lempo na kokende na centre de santé. | Je fais confiance aux infirmiers. Kasi nasengeli kozwaba bus miba lempo na kokende na centre de santé. |
| 8 | Nazali kobanga te, mais le centre ferme avant la fin de mon travail. | Nazaliko bangate. Mais le centre ferme avant la fin de mon travail. | Nazaliko bangate. Mais le centre ferme avant la fin de mon travail. |
| 9 | Nalingi kaka koyoka malamu soki mangwele ezali pona bana na ngai, tango ya kosolola ezali na ntina mingi. | Nalingi kakoyoka. Malamu soki. Mangwele ezalipona bana na ngai. Tango yakosolola. Ezali nanti na mingi. | Nalingi kakoyoka. Malamu soki, mangwele ezali pona bana na ngai. Tango yakosolola. Ezali nanti na mingi. |
| 10 | Nalingi kosukisa lisolo awa. Matondi mingi. | Nalingi kosukisa lisolo awa. Matondi mingi. | Na lingi kosukisa lisolo awa. Matondi mingi. |

</details>
