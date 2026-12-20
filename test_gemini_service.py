import unittest

from services.gemini_service import GeminiServiceError, _validate_style_advice


class GeminiAdviceValidationTests(unittest.TestCase):
    def valid_advice(self):
        return {
            "overview": "A calm, functional room plan.",
            "recommendations": ["Keep the walkways open."],
            "layout_ideas": ["Place the largest piece along the longest clear wall."],
            "priority_actions": ["Reuse existing furniture before shopping."],
            "budget_tips": ["Refresh textiles before replacing furniture."],
            "furniture": [{
                "name": "Compact side table",
                "description": "Choose a scale that leaves a clear path.",
                "estimated_cost": 2500,
            }],
            "palette": [
                {"name": "Warm white", "hex": "#f4f0e7", "role": "Primary"},
                {"name": "Sage", "hex": "#8A9B86", "role": "Secondary"},
                {"name": "Clay", "hex": "#C7866B", "role": "Accent"},
                {"name": "Oak", "hex": "#B89468", "role": "Furniture"},
            ],
        }

    def test_validates_and_normalizes_room_ideas(self):
        advice = _validate_style_advice(self.valid_advice(), 10000)
        self.assertEqual(advice["layout_ideas"], ["Place the largest piece along the longest clear wall."])
        self.assertEqual(advice["priority_actions"], ["Reuse existing furniture before shopping."])
        self.assertEqual(advice["budget_tips"], ["Refresh textiles before replacing furniture."])
        self.assertEqual(advice["palette"][0]["hex"], "#F4F0E7")

    def test_rejects_furniture_estimates_over_budget(self):
        advice = self.valid_advice()
        advice["furniture"][0]["estimated_cost"] = 10001
        with self.assertRaises(GeminiServiceError):
            _validate_style_advice(advice, 10000)


if __name__ == "__main__":
    unittest.main()
