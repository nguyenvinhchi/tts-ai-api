"""Preset samples for the Design tab: instruction + sample text pairs from docs/guides/voice-design.md.

Keep these in step with the guide (section 5 sample texts, section 6 worked examples, section 7 A/B tests).
Each preset has `listen_for`: what a person should check by ear after designing the voice.
"""

from __future__ import annotations

S1 = ("Good morning, everyone. Let's look at today's lesson together. Open your book to page twelve, "
      "read the first paragraph, and tell me the main idea in one sentence. Take your time.")
S2 = ("Good evening. Here are the main stories tonight. Officials announced new measures this afternoon, "
      "and experts expect the changes to take effect next month. We will bring you more details as they "
      "become available.")
S3 = ("Hi there, welcome aboard! We're starting with a quick tour, so grab a seat and follow me. There's so much "
      "to see today, and I think you're going to love the next hour. Let's get going!")
S4 = ("Take a slow breath in. Let it out gently. The room is quiet, and nothing needs your attention right now. "
      "Notice the weight of your shoulders, and let them soften a little more with each breath.")
S5 = ("Attention, attention. The server in the main data center is down. Stop all deployments now, and do not "
      "restart anything until the on-call engineer confirms. I repeat, stop all deployments now.")
S6 = ("Thank you for calling. I understand the payment failed, and I'm sorry for the trouble. Let me check your "
      "account now. It will only take a moment, and then I'll walk you through the fix.")
S7 = ("Once upon a time, a little fox found a shiny key under a tree. 'Who lost this?' she wondered, looking left "
      "and right. Then she heard a soft voice from the hill, and she ran toward it.")
S8 = ("Don't say anything yet. The meeting is still going on in the next room, and they can hear us through the "
      "wall. Just wait here with me for a minute.")
S9 = ("Quick update on the sprint. The login bug is fixed, but the release is waiting on one code review. Can "
      "someone check it by Wednesday? If you're blocked, tell me early so we can plan around it.")
S10 = ("I'm sorry to tell you this, but the project has been cancelled. Thank you for all the hard work you put "
       "into it. We will talk about what comes next on Monday.")

SAMPLES: list[dict] = [
    {"id": "teacher", "label": "Classroom teacher (warm, British)",
     "instruction": "Female, 30s, warm and patient, medium pace, calm and encouraging, medium volume, British accent, for a classroom lesson.",
     "sample_text": S1,
     "listen_for": "Warm and patient tone. Clear, medium pace. British vowels. Sounds like a teacher, not a robot."},
    {"id": "news", "label": "News anchor (deep, serious)",
     "instruction": "Male, 50s, deep and resonant, serious and composed, slow pace, medium-loud volume, American accent, for a news broadcast.",
     "sample_text": S2,
     "listen_for": "Low pitch for a man. Slow, even pace. Serious, no smile in the voice. American vowels."},
    {"id": "guide", "label": "Tour guide (cheerful, loud)",
     "instruction": "Young male, late teens, bright and lively, fast pace with a rising tone, loud and projecting volume, neutral accent, for a tour guide.",
     "sample_text": S3,
     "listen_for": "Bright and energetic. Fast pace. Clearly louder than the calm voices. Young sounding."},
    {"id": "meditation", "label": "Meditation guide (soft, slow)",
     "instruction": "Female, 40s, soothing and gentle, slow steady pace, soft quiet volume, neutral accent, for a meditation session.",
     "sample_text": S4,
     "listen_for": "Soft and quiet. Slow with long pauses. Calm, no sharp sounds."},
    {"id": "alert", "label": "Emergency alert (urgent, loud)",
     "instruction": "Male, 30s, urgent and firm, fast pace, loud projecting volume, neutral accent, for an emergency alert.",
     "sample_text": S5,
     "listen_for": "Urgent and firm. Fast. Loud. Should feel like an alarm, not a conversation."},
    {"id": "support", "label": "Support agent (friendly, Australian)",
     "instruction": "Female, 20s, friendly and professional, medium pace, medium volume, Australian accent, for customer support.",
     "sample_text": S6,
     "listen_for": "Friendly but professional. Medium pace and volume. Australian vowels, if the model follows the accent."},
    {"id": "story", "label": "Story narrator (expressive)",
     "instruction": "Female, 30s, expressive and warm, varied pace, soft volume with dramatic pauses, neutral accent, for a children's story.",
     "sample_text": S7,
     "listen_for": "Pace changes with the story. Pauses before 'Who lost this?'. Warm, not flat."},
    {"id": "whisper", "label": "Thriller whisper (secret)",
     "instruction": "Male, 30s, quiet and secretive, slow pace, whispering very soft volume, neutral accent, for a thriller scene.",
     "sample_text": S8,
     "listen_for": "Whispery, breathy, very soft. Slow. Should be hard to hear at a distance."},
    {"id": "standup", "label": "Team standup (calm, friendly)",
     "instruction": "Male, 30s, calm and friendly, medium pace, medium volume, neutral accent, for a team standup.",
     "sample_text": S9,
     "listen_for": "Relaxed colleague voice. Medium everything. Fits a daily meeting."},
    {"id": "announcement", "label": "Announcement (gentle, sad)",
     "instruction": "Female, 40s, gentle and sad, slow pace, low soft volume, neutral accent, for an announcement.",
     "sample_text": S10,
     "listen_for": "Sad, gentle, slow, soft. The words should sound like bad news."},
    # A/B tests from section 7 of the guide: same sample, one part changed.
    {"id": "ab_pace_slow", "label": "A/B pace: slow",
     "instruction": "Female, 30s, warm, slow pace, neutral accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B pace: fast'. Same words; this one should be clearly slower."},
    {"id": "ab_pace_fast", "label": "A/B pace: fast",
     "instruction": "Female, 30s, warm, fast pace, neutral accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B pace: slow'. Same words; this one should be clearly faster."},
    {"id": "ab_volume_medium", "label": "A/B volume: medium",
     "instruction": "Male, 30s, calm, medium volume, neutral accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B volume: whisper'. Normal loudness."},
    {"id": "ab_volume_whisper", "label": "A/B volume: whisper",
     "instruction": "Male, 30s, calm, whispering very soft volume, neutral accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B volume: medium'. Breathy and very soft. Does the model follow 'whisper'?"},
    {"id": "ab_emotion_neutral", "label": "A/B emotion: neutral",
     "instruction": "Female, 30s, neutral, medium pace.", "sample_text": S1,
     "listen_for": "Compare with 'A/B emotion: sad'. Flat, no feeling."},
    {"id": "ab_emotion_sad", "label": "A/B emotion: sad",
     "instruction": "Female, 30s, sad and gentle, medium pace.", "sample_text": S1,
     "listen_for": "Compare with 'A/B emotion: neutral'. Should sound sad or low-spirited."},
    {"id": "ab_accent_neutral", "label": "A/B accent: neutral",
     "instruction": "Female, 30s, warm, neutral accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B accent: British'. Plain vowels."},
    {"id": "ab_accent_british", "label": "A/B accent: British",
     "instruction": "Female, 30s, warm, British accent.", "sample_text": S1,
     "listen_for": "Compare with 'A/B accent: neutral'. British vowels, such as in 'today' and 'paragraph'."},
]

# Dropdown choices for the instruction builder.
BUILDER = {
    "gender": ["", "female", "male", "neutral"],
    "age": ["", "child", "teenager", "young adult", "20s", "30s", "40s", "50s", "senior"],
    "pace": ["", "slow", "medium", "fast"],
    "emotion": ["", "calm", "warm", "cheerful", "serious", "gentle", "soothing", "urgent", "sad", "neutral", "lively"],
    "volume": ["", "whispering very soft", "soft", "medium", "loud", "loud and projecting"],
    "accent": ["", "neutral", "British", "American", "Australian"],
}


def build_instruction(gender: str, age: str, quality: str, pace: str, emotion: str, volume: str,
                      accent: str, context: str) -> str:
    """Join the chosen parts in guide order: gender, age, quality, pace, emotion, volume, accent, context."""
    parts: list[str] = []
    for value in (gender, age, quality.strip()):
        if value:
            parts.append(value)
    if pace:
        parts.append(f"{pace} pace")
    if emotion:
        parts.append(emotion)
    if volume:
        parts.append(f"{volume} volume")
    if accent:
        parts.append(f"{accent} accent")
    text = ", ".join(parts)
    if context.strip():
        text += f", for {context.strip().rstrip('.')}"
    return text + "." if text else ""
