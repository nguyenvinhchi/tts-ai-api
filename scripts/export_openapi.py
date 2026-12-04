"""Write the API's OpenAPI spec to docs/openapi.json (share with client developers).

Usage: uv run python scripts/export_openapi.py
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root, so `app` imports

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


class _NoEngine:
    """The spec does not depend on the engine, so skip loading the model."""

    def load(self) -> None: ...
    def prepare_voice(self, ref_wav_path): ...
    def synthesize(self, text, prompt): ...


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    settings = Settings(data_dir=tmp, tts_model="", tts_device="cpu", tts_dtype="float32",
                        max_text_chars=500, max_upload_mb=25)
    spec = create_app(settings=settings, engine=_NoEngine()).openapi()
    out = Path("docs/openapi.json")
    out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(spec['paths'])} paths)")


if __name__ == "__main__":
    main()
