# Vision
This project build api serving TTS: client passing input text + voice ID or name system support.

Client can create a voice like a school boy/girl short audio: audio file + meta data description which system should save after create voice

Client can get list of voice system support, so it know how to call TTS with which voice.

Client request TTS with a voice ID, so it can use generated TTS audio with custom audio feature

No security concern for now, just for internal usage.

TTS LLM model: I want to try advance TTS model like Qwen3, but not limited to. The model should be small enough to run on my MAC air M2 16GB ram first, later when port this api to my MAC Studio M2 64GB RAM I can use larger model version. Simple model like Kokoro is not my choice for this project when my understanding is their capability is limited (fixed voice, no customization)

# terms

## Zero-shot
Zero-shot voice cloning means cloning someone’s voice on the fly from just one tiny audio sample (typically 3–10 seconds)—without retraining or fine-tuning the AI model on that person

In machine learning, "zero-shot" means a model performs a task on a new subject it was never trained on (zero training examples of that specific speaker during weight updates).

Instead of memorizing a specific actor's voice during training, a model like Qwen3-TTS was trained on hundreds of thousands of hours of diverse speakers. During that training, it learned how to separate:

Speaker identity (timbre): Pitch range, vocal cord texture, resonance, and accent.

Linguistic content & prosody: The actual words being spoken, rhythm, and intonation.

When a client uploads a 5-second clip, the model extracts a mathematical fingerprint (an acoustic prompt / speaker embedding) of how that voice sounds, and immediately applies that fingerprint to generate brand-new sentences the speaker never said.

What It Captures Well: Vocal timbre, gender/age quality, accent, and the general speaking energy present in the 5-second sample.

Limits: Because it only hears a few seconds, it won't automatically know how that person sounds when screaming if the sample was a calm whisper—which is why matching the reference clip's mood (or storing 2–3 reference clips per emotion) works so well in production.

## Few-Shot / Fine-Tuning

5–30+ minutes of clean recordings; Yes. You update model weights specifically for that speaker; Minutes to hours of GPU training per voice; higher accuracy for subtle nuances.
