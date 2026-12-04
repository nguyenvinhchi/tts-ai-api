# Guide: write voice-design instructions and sample texts

For MVP 5 (voice design, see [spec.md](../spec.md)). Use this to write the `instruction` and `sample_text` for `POST /v1/voices/design`, and to test them by ear.

**Status:** built (MVP 5). Machine checks on the VoiceDesign model passed for one example: the sample text is recognized, and the pitch fits the instruction's gender (see [SPIKE.md](../SPIKE.md)). Accent, emotion and volume are not checked yet. Treat every example as a starting point and check it by listening. The sources are listed at the end.

---

## 1. What the instruction does

The instruction is a **plain-English description** of the voice. The model reads the words and tries to produce a voice that matches. It does not take numbers or settings. So:

- Say what you hear, not what you want to feel about the voice ("deep and calm", not "a nice voice").
- Name several qualities together. "Female voice" alone gives the model too little to work with.
- Keep it to one or two sentences. Describe one speaker only.

The same instruction can give a different voice each time, because the model samples. That is why MVP 5 saves the generated clip as the voice, instead of describing it on every request. If the first take is not right, generate again and keep the best one.

---

## 2. How to build an instruction

Write the parts in this order. Gender first, because a note from a fine-tune user says that leading with emotion can pull the timbre to the wrong gender.

| # | Part | Example words | Needed? |
|---|---|---|---|
| 1 | Gender | male, female, neutral | Yes |
| 2 | Age | child, teenager, young adult, middle-aged, senior; or "30s", "around 40" | Yes |
| 3 | Voice quality | deep, resonant, crisp, husky, mellow, sweet, warm, bright, powerful | Yes (one or two) |
| 4 | Pitch | high, medium, low, slightly low | Optional |
| 5 | Pace | slow, medium, fast, slightly fast, steady, varied | Yes |
| 6 | Emotion or attitude | calm, cheerful, serious, gentle, lively, composed, sad, urgent, incredulous | Yes |
| 7 | Volume | whisper, very soft, soft, medium, loud, projecting | Yes for quiet or loud voices |
| 8 | Accent | British, American, Australian, neutral | Optional, but say "neutral" if you need a clear default |
| 9 | Context (use case) | classroom lesson, news broadcast, customer support, bedtime story, emergency alert | Recommended |

**Example, built from the parts:**
> Female, 30s, warm and patient, medium pace, calm and encouraging, medium volume, British accent, for a classroom lesson.

---

## 3. Word lists

Use these words. They come from the Alibaba Model Studio voice-design page (dimension list) and from the one example in the installed `qwen_tts` demo.

**Gender:** male, female, neutral
**Age:** child (5–12), teenager (13–18), young adult (19–35), middle-aged (36–55), senior (55+)
**Pitch:** high, medium, low, slightly high, slightly low
**Pace:** fast, medium, slow, slightly fast, slightly slow, steady
**Emotion:** cheerful, calm, gentle, serious, lively, composed, soothing, sad, urgent, incredulous, excited
**Quality:** resonant, crisp, husky, mellow, sweet, deep, powerful, bright, warm
**Use case:** news broadcast, advertising, audiobook, animation character, voice assistant, documentary narration (from the official list); classroom, customer support, team standup, emergency alert, bedtime story, meditation (our own)

### Volume (not in the official list)

The official page does not list volume words. These come from third-party notes and the demo, so test each one:

| Want | Words to try |
|---|---|
| Very quiet | whispering, very soft, barely audible |
| Quiet | soft, quiet, low volume |
| Normal | medium volume, conversational volume |
| Loud | loud, projecting, carries across a room |
| Very loud | booming, shouting (test first; may distort) |

### Emotion and attitude in a sentence

The demo's example is a good pattern: name the attitude and how it changes over time.
> Speak in an incredulous tone, but with a hint of panic beginning to creep into your voice.

The same pattern works for other moods: "Speak calmly and warmly, with a slight smile in your voice."

### Accent (not in the official list)

"British accent", "American accent", "Australian accent" and "neutral accent" are common phrasing. Test that the accent comes through; the model may ignore it.

---

## 4. Rules that help

1. **Be specific.** "Deep, slow, calm" beats "good voice".
2. **Combine dimensions.** Gender, age, quality, pace, emotion, volume, context.
3. **Do not contradict yourself.** "Loud whisper" or "fast and very slow" gives unclear results.
4. **Describe, do not judge.** "Crisp articulation" is objective. "Beautiful" is not.
5. **Do not name a real person.** The official page says the model does not support imitating a specific person (for example a celebrity).
6. **Keep it short.** One or two sentences, about 40 words or less. The Alibaba API limits the prompt to 500 characters and English or Chinese. Our local limit is not known yet; keep under about 300 characters until tested.
7. **Give one use case.** It helps the model pick a style. Put it last.

---

## 5. Sample text library

`sample_text` is what the new voice speaks once. It becomes the reference clip, so it must be **10–30 seconds** (the server rejects anything else).

**Length rule:** about 2.5 words per second at a normal pace. So 25–40 words usually gives 10–16 s. Slow speech takes longer per word; fast speech takes less. Check the real length in the saved voice (`duration_s`).

**What makes a good sample text:**
- Complete sentences with normal punctuation. The model reads the punctuation as pacing.
- The emotion of the text should match the instruction. A sad instruction with a cheerful text gives a confused voice.
- Real, everyday English. Avoid names, numbers and unusual words the model may stumble on.
- Mix short and long sentences, so the clip shows the pace.

Word counts below are counted by hand. Durations are estimates until tested.

| ID | Context and tone | Sample text | Words | Est. length |
|---|---|---|---|---|
| S1 | Classroom, warm, neutral | "Good morning, everyone. Let's look at today's lesson together. Open your book to page twelve, read the first paragraph, and tell me the main idea in one sentence. Take your time." | 31 | 12–15 s |
| S2 | News, serious, slow | "Good evening. Here are the main stories tonight. Officials announced new measures this afternoon, and experts expect the changes to take effect next month. We will bring you more details as they become available." | 34 | 13–17 s |
| S3 | Tour guide, cheerful, fast | "Hi there, welcome aboard! We're starting with a quick tour, so grab a seat and follow me. There's so much to see today, and I think you're going to love the next hour. Let's get going!" | 36 | 11–14 s |
| S4 | Meditation, calm, soft | "Take a slow breath in. Let it out gently. The room is quiet, and nothing needs your attention right now. Notice the weight of your shoulders, and let them soften a little more with each breath." | 36 | 15–20 s |
| S5 | Emergency alert, urgent, loud | "Attention, attention. The server in the main data center is down. Stop all deployments now, and do not restart anything until the on-call engineer confirms. I repeat, stop all deployments now." | 31 | 10–13 s |
| S6 | Customer support, friendly | "Thank you for calling. I understand the payment failed, and I'm sorry for the trouble. Let me check your account now. It will only take a moment, and then I'll walk you through the fix." | 35 | 13–16 s |
| S7 | Children's story, expressive | "Once upon a time, a little fox found a shiny key under a tree. 'Who lost this?' she wondered, looking left and right. Then she heard a soft voice from the hill, and she ran toward it." | 37 | 14–18 s |
| S8 | Whisper, secret, very soft | "Don't say anything yet. The meeting is still going on in the next room, and they can hear us through the wall. Just wait here with me for a minute." | 30 | 12–16 s |
| S9 | Team standup, calm, friendly | "Quick update on the sprint. The login bug is fixed, but the release is waiting on one code review. Can someone check it by Wednesday? If you're blocked, tell me early so we can plan around it." | 37 | 13–17 s |
| S10 | Bad news, gentle, sad | "I'm sorry to tell you this, but the project has been cancelled. Thank you for all the hard work you put into it. We will talk about what comes next on Monday." | 32 | 12–15 s |

---

## 6. Worked examples

Each row is one designed voice: the `instruction` to send, and the `sample_text` to pair with it. The sample text comes from section 5.

| Name | Instruction | Sample |
|---|---|---|
| Classroom teacher | Female, 30s, warm and patient, medium pace, calm and encouraging, medium volume, British accent, for a classroom lesson. | S1 |
| News anchor | Male, 50s, deep and resonant, serious and composed, slow pace, medium-loud volume, American accent, for a news broadcast. | S2 |
| Tour guide | Young male, late teens, bright and lively, fast pace with a rising tone, loud and projecting volume, neutral accent, for a tour guide. | S3 |
| Meditation guide | Female, 40s, soothing and gentle, slow steady pace, soft quiet volume, neutral accent, for a meditation session. | S4 |
| Emergency alert | Male, 30s, urgent and firm, fast pace, loud projecting volume, neutral accent, for an emergency alert. | S5 |
| Support agent | Female, 20s, friendly and professional, medium pace, medium volume, Australian accent, for customer support. | S6 |
| Story narrator | Female, 30s, expressive and warm, varied pace, soft volume with dramatic pauses, neutral accent, for a children's story. | S7 |
| Thriller whisper | Male, 30s, quiet and secretive, slow pace, whispering very soft volume, neutral accent, for a thriller scene. | S8 |
| Team standup | Male, 30s, calm and friendly, medium pace, medium volume, neutral accent, for a team standup. | S9 |
| Announcement | Female, 40s, gentle and sad, slow pace, low soft volume, neutral accent, for an announcement. | S10 |

---

## 7. Test each voice before you keep it

1. **Generate 3 takes** with the same instruction and sample. Listen to all three.
2. **Check the instruction is followed:** gender, age, pace, emotion, volume, accent. Mark each one yes, partly, or no.
3. **Check the length:** 10–30 s. The server rejects other lengths.
4. **Check stability:** use the saved voice for two different sentences. Does it sound like the same person?
5. **Keep the best take.** Name the voice with its context, so you can find it later.

### Test one variable at a time

Use the same sample text and change one part of the instruction. This shows what the model reacts to.

| Test | Instruction A | Instruction B | What to listen for |
|---|---|---|---|
| Pace | "Female, 30s, warm, slow pace, neutral accent." | "Female, 30s, warm, fast pace, neutral accent." | Speed of the whole clip |
| Volume | "Male, 30s, calm, medium volume, neutral accent." | "Male, 30s, calm, whispering very soft volume, neutral accent." | Loudness and breath |
| Emotion | "Female, 30s, neutral, medium pace." | "Female, 30s, sad and gentle, medium pace." | Tone of voice |
| Accent | "Female, 30s, warm, neutral accent." | "Female, 30s, warm, British accent." | Vowels and rhythm |
| Context | "Male, 40s, calm, medium pace." | "Male, 40s, calm, medium pace, for a news broadcast." | Delivery style |

Record which words had an effect. These results belong in `docs/SPIKE.md` once you have run them.

---

## 8. Try it in the console

The console's **Design** tab has the presets from this guide (`demo/design_samples.py`). Pick a sample to fill the fields and read its "Listen for" note, or build an instruction from dropdowns. Press **Design voice**, wait about 45 s, and listen to the preview. The A/B presets differ in one part only.

## 9. Known gaps

- **Volume and accent words** are not in the official list. Test them. Accent and volume are not yet checked on the real model.
- **The local model's limits** (instruction length, supported languages) are not known. The Alibaba page covers its cloud API only.
- **A designed voice may change** between takes. Save the take you like.
- **Sample text in other languages** is not tested. The spec is English only (D2).

---

## Sources

- Alibaba Cloud Model Studio, voice design: <https://help.aliyun.com/en/model-studio/qwen-tts-voice-design> (dimension list, example descriptions, limits: English or Chinese, 500 characters; cloud API, not the local model)
- Qwen3-TTS demo, installed with the `qwen_tts` package: `cli/demo.py`, voice-design tab (the "incredulous tone" example)
- Getstream, Qwen3 voice design walkthrough: <https://getstream.io/blog/qwen3-voice-design/> (volume and emotion examples; third-party. From a search summary, not opened.)
- Community fine-tune notes on prompt order (gender first): <https://huggingface.co/macminix/qwen3_voice_design_t6> (third-party. From a search summary, not opened.)
- The official Qwen guide at mintlify.com returned HTTP 410 (gone) and could not be read.
