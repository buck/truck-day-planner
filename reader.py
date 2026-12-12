"""Read photos of hand-filled pallet count sheets with Claude.

Today the afternoon pallet count is written on paper. A photo of each sheet
goes in, and a table of stops with dry, cooler and freezer pallets comes out,
with Claude's confidence for each row. The dispatcher checks and corrects the
table before the plan uses it.

The sheets carry partner IDs, order numbers and pallet counts only. Those are
partner business records, which MCFB allows into Claude. There is no neighbor
data on them.

Credentials: the Anthropic SDK finds them itself, from `ant auth login` or the
ANTHROPIC_API_KEY environment variable. Never put a key in a file.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE_READING = HERE / "static" / "samples" / "sample-reading.json"
MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "sheets": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "image": {"type": "integer", "description": "1-based index of the photo"},
                    "kind": {"type": "string", "enum": ["printed count form", "handwritten note", "other"]},
                    "delivery_date": {"type": "string", "description": "As written, or empty"},
                    "counted_by": {"type": "string", "description": "Initials as written, or empty"},
                },
                "required": ["image", "kind", "delivery_date", "counted_by"],
                "additionalProperties": False,
            },
        },
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "image": {"type": "integer"},
                    "partner_id": {"type": "string", "description": "Like P-014. For a mobile market, the host partner's ID."},
                    "order_no": {"type": "string", "description": "As written, or empty"},
                    "dry": {"type": "integer"},
                    "cooler": {"type": "integer"},
                    "freezer": {"type": "integer"},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "reading_note": {"type": "string", "description": "Why confidence is not high, or what was crossed out. Empty if nothing to say."},
                },
                "required": ["image", "partner_id", "order_no", "dry", "cooler", "freezer", "confidence", "reading_note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["sheets", "rows"],
    "additionalProperties": False,
}

PROMPT = """These are phone photos of pallet count sheets from a food bank warehouse. Each afternoon a
warehouse worker counts the pallets staged for each next-day delivery stop and writes the counts by
hand, either on a printed form or on plain paper. A dispatcher will use your reading to plan trucks,
after checking it.

Return one row per stop you can see:
- partner_id: the partner ID as written, normalised to the form P-### (the printed form pre-prints "P-").
  A mobile market line gets the host partner's ID.
- dry, cooler, freezer: whole pallet counts. "cool", "cooler", "ref" and "refrigerated" all mean cooler;
  "frz" means freezer. An empty box or a temperature not mentioned is 0.
- If a number is crossed out and another written beside it, use the new number and say so in reading_note.
- confidence: "high" when the row is clearly legible; "medium" when you corrected for a crossing-out
  or minor ambiguity; "low" when a digit or ID could reasonably be read two ways. Say which readings
  are possible in reading_note. Do not guess silently: the dispatcher would rather check one row than
  load a truck wrong.
- Read only what is on the sheets. Do not add stops that are not written down.

Partner IDs on today's delivery list, for reference only (report what is written even if it differs): {ids}"""


def read_sheets(images: list[dict], expected_ids: list[str]) -> dict:
    """images: [{"media_type": "image/jpeg", "data": <base64>}, ...]"""
    import anthropic  # imported here so the planner runs without it

    client = anthropic.Anthropic()
    content = []
    for i, im in enumerate(images, 1):
        content.append({"type": "text", "text": f"Photo {i}:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": im["media_type"], "data": im["data"]}})
    content.append({"type": "text", "text": PROMPT.format(ids=", ".join(sorted(expected_ids)))})

    t0 = time.time()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        # If a safety classifier declines, the API retries on a fallback model within the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": content}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to read these images.")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("The reading was cut off. Try fewer photos at a time.")
    text = next(b.text for b in resp.content if b.type == "text")
    out = json.loads(text)
    out["source"] = "live"
    out["model"] = resp.model
    out["seconds"] = round(time.time() - t0, 1)
    return out


def sample_reading() -> dict:
    out = json.loads(SAMPLE_READING.read_text())
    out["source"] = "saved"
    return out
