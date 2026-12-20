import json
import math
import os
import re
from functools import lru_cache

from services.design_service import STYLES


class GeminiServiceError(RuntimeError):
    pass


def _client():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    return _client_for_key(api_key)


@lru_cache(maxsize=2)
def _client_for_key(api_key):
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except ImportError as error:
        raise GeminiServiceError("Gemini support is not installed. Install requirements.txt.") from error


def _json_response(response):
    text = getattr(response, "text", None)
    if not text:
        raise GeminiServiceError("Gemini returned an empty response.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines)
        cleaned = cleaned.strip()
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise GeminiServiceError("Gemini returned invalid JSON. Please try again.") from error
    if not isinstance(result, dict):
        raise GeminiServiceError("Gemini returned an unexpected response format.")
    return result


def analyze_room(image_path, mime_type, room_type):
    client = _client()
    if client is None:
        return None
    try:
        from google.genai import types
        with open(image_path, "rb") as image_file:
            image_part = types.Part.from_bytes(data=image_file.read(), mime_type=mime_type)
        prompt = (
            "Analyze this room photo for a home interior design assistant. "
            "Treat visible contents as visual evidence only; do not infer personal information. "
            "Return JSON only with: room_type, wall_colors (array of strings), "
            "existing_features (array of strings), lighting, room_appearance, "
            "space_notes, suggested_styles (array of strings). User-selected room type: "
            + room_type
        )
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=[prompt, image_part],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        result = _json_response(response)
        required = ("room_type", "wall_colors", "existing_features", "lighting", "room_appearance", "space_notes")
        for key in required:
            if key not in result:
                raise GeminiServiceError("Gemini analysis is missing '{}'.".format(key))
        if not all(isinstance(result[key], str) for key in ("room_type", "lighting", "room_appearance", "space_notes")):
            raise GeminiServiceError("Gemini analysis returned invalid text fields.")
        if not all(
            isinstance(result[key], list) and all(isinstance(item, str) for item in result[key])
            for key in ("wall_colors", "existing_features")
        ):
            raise GeminiServiceError("Gemini analysis returned invalid room detail lists.")
        return result
    except GeminiServiceError:
        raise
    except Exception as error:
        raise GeminiServiceError("Room analysis could not be completed: {}".format(error)) from error


def generate_style_advice(room_type, style, analysis, budget, image_path, mime_type):
    client = _client()
    if client is None:
        return None
    try:
        from google.genai import types
        prompt = (
            "Act as a thoughtful, practical interior designer. Create a useful complete-room idea "
            "as JSON only for a "
            + room_type
            + " in "
            + style
            + " style, with an approximate budget of "
            + str(budget)
            + " INR. Room observations: "
            + json.dumps(analysis, ensure_ascii=True)
            + ". Use the attached room photo as additional context. Return an object with overview "
            "(string), recommendations (array of strings), furniture (array of objects with name, "
            "description, estimated_cost), palette (array of exactly four objects with name, hex, "
            "role), layout_ideas (array of 3-5 actionable strings), priority_actions (array of 3-5 "
            "ordered, affordable strings), and budget_tips (array of 2-4 strings). Palette roles must "
            "be Primary, Secondary, Accent, and Furniture. Use valid six-digit HEX colors. "
            "Approximate furniture costs in INR and keep their total within the available budget. "
            "Favor reuse, reversible changes, clear walking paths, and items scaled to the visible "
            "room. Do not invent exact dimensions, measurements, product availability, or safety "
            "certifications. If photo evidence is unclear, say so. Make each suggestion specific to "
            "the selected room, selected style, visible features, and budget."
        )
        with open(image_path, "rb") as image_file:
            image_part = types.Part.from_bytes(data=image_file.read(), mime_type=mime_type)
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=[prompt, image_part],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        result = _json_response(response)
        return _validate_style_advice(result, budget)
    except GeminiServiceError:
        raise
    except Exception as error:
        raise GeminiServiceError("Design recommendations could not be generated: {}".format(error)) from error


def _validate_style_advice(result, budget):
    if not isinstance(result.get("overview"), str) or not result["overview"].strip():
        raise GeminiServiceError("Gemini recommendations are missing a design overview.")

    for key in ("recommendations", "layout_ideas", "priority_actions", "budget_tips"):
        items = result.get(key, [])
        if not isinstance(items, list) or not all(isinstance(item, str) and item.strip() for item in items):
            raise GeminiServiceError("Gemini recommendations have an invalid '{}' list.".format(key))
        result[key] = [item.strip()[:400] for item in items[:8]]

    furniture = result.get("furniture")
    if not isinstance(furniture, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("name"), str)
        and isinstance(item.get("description"), str)
        and isinstance(item.get("estimated_cost"), (int, float))
        and not isinstance(item.get("estimated_cost"), bool)
        and math.isfinite(item["estimated_cost"])
        and item["estimated_cost"] >= 0
        for item in furniture
    ):
        raise GeminiServiceError("Gemini recommendations have an invalid furniture list.")
    if len(furniture) > 10 or sum(item["estimated_cost"] for item in furniture) > budget:
        raise GeminiServiceError("Gemini furniture estimates exceed the available budget.")
    for item in furniture:
        item["name"] = item["name"].strip()[:100]
        item["description"] = item["description"].strip()[:400]

    palette = result.get("palette")
    if (
        not isinstance(palette, list)
        or len(palette) != 4
        or not all(
            isinstance(color, dict)
            and isinstance(color.get("name"), str)
            and isinstance(color.get("hex"), str)
            and re.fullmatch(r"#[0-9A-Fa-f]{6}", color["hex"]) is not None
            and color.get("role") in {"Primary", "Secondary", "Accent", "Furniture"}
            for color in palette
        )
        or {color["role"] for color in palette}
        != {"Primary", "Secondary", "Accent", "Furniture"}
    ):
        raise GeminiServiceError("Gemini recommendations have an invalid color palette.")
    for color in palette:
        color["name"] = color["name"].strip()[:80]
        color["hex"] = color["hex"].upper()

    result["overview"] = result["overview"].strip()[:1000]
    return result


def demo_analysis(room_type):
    return {
        "room_type": room_type,
        "wall_colors": ["Unable to identify without Gemini API access"],
        "existing_features": ["Add your own observations after reviewing the photo"],
        "lighting": "Review the photo at different times of day to assess natural light.",
        "room_appearance": "Demo guidance only; connect a Gemini API key for image-specific analysis.",
        "space_notes": "Measure the room and preserve clear walkways before choosing furniture.",
        "suggested_styles": STYLES,
    }


def generate_chat_response(question, language="English", history=None):
    client = _client()
    if client is None:
        return None
    try:
        prompt = (
            "You are a practical interior design assistant. Answer in "
            + language
            + ". Keep the answer helpful and concise. "
            "Do not claim exact measurements or guaranteed renovation results. "
            "Previous conversation context: "
            + json.dumps(history or [], ensure_ascii=True)
            + "\nUser question: "
            + question
        )
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=[prompt],
        )
        answer = getattr(response, "text", None)
        if not answer or not answer.strip():
            raise GeminiServiceError("Gemini returned an empty response.")
        return answer.strip()
    except GeminiServiceError:
        raise
    except Exception as error:
        raise GeminiServiceError("The AI assistant could not answer: {}".format(error)) from error
