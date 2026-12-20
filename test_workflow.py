import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import create_app


class RoomAdvisorWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-key",
            "DATABASE": root / "test.sqlite",
            "UPLOAD_FOLDER": root / "uploads",
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf(self, endpoint):
        response = self.client.get(endpoint)
        self.assertEqual(response.status_code, 200)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        if match:
            return match.group(1).decode()
        with self.client.session_transaction() as session:
            self.assertIn("_csrf_token", session)
            return session["_csrf_token"]

    def image_bytes(self):
        buffer = io.BytesIO()
        Image.new("RGB", (320, 220), "#d8cbb8").save(buffer, format="PNG")
        return buffer.getvalue()

    def register(self):
        token = self.csrf("/register")
        response = self.client.post("/register", data={
            "csrf_token": token,
            "name": "Room Tester",
            "email": "tester@example.com",
            "password": "secure-pass-123",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your account is ready", response.data)

    def test_public_pages_and_authentication_cycle(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/about").status_code, 200)
        self.register()
        token = self.csrf("/dashboard")
        response = self.client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"You have been logged out", response.data)

        token = self.csrf("/login")
        response = self.client.post("/login", data={
            "csrf_token": token,
            "email": "tester@example.com",
            "password": "secure-pass-123",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your dashboard", response.data)

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_complete_room_design_workflow_and_history(self):
        self.register()
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

        token = self.csrf("/upload")
        response = self.client.post("/upload", data={
            "csrf_token": token,
            "room_name": "Sunny lounge",
            "room_type": "Living Room",
            "room_image": (io.BytesIO(self.image_bytes()), "room.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Demo guidance", response.data)
        self.assertIn(b"Sunny lounge", response.data)

        with self.app.app_context():
            from database import get_db
            created_room = get_db().execute("SELECT id, image_path FROM rooms").fetchone()
            room_id = created_room["id"]

        image_response = self.client.get("/uploads/" + created_room["image_path"])
        self.assertEqual(image_response.status_code, 200)
        image_response.close()
        self.assertEqual(self.client.get("/static/uploads/" + created_room["image_path"]).status_code, 404)
        self.assertEqual(
            self.app.test_client().get("/uploads/" + created_room["image_path"]).status_code,
            302,
        )
        self.assertEqual(self.client.get("/uploads/not-owned.jpg").status_code, 404)
        token = self.csrf("/rooms/{}/recommendations".format(room_id))
        response = self.client.post("/rooms/{}/recommendations".format(room_id), data={
            "csrf_token": token,
            "style": "Scandinavian",
            "budget": "40000",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Scandinavian", response.data)
        self.assertEqual(self.client.get("/rooms/{}/palette".format(room_id)).status_code, 200)
        self.assertEqual(self.client.get("/rooms/{}/furniture".format(room_id)).status_code, 200)
        self.assertEqual(self.client.get("/rooms/{}/preview".format(room_id)).status_code, 200)

        token = self.csrf("/rooms/{}/budget".format(room_id))
        response = self.client.post("/rooms/{}/budget".format(room_id), data={
            "csrf_token": token,
            "budget": "25000",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"25,000", response.data)

        history_response = self.client.get("/history")
        self.assertIn(b"Sunny lounge", history_response.data)
        with self.app.app_context():
            from database import get_db
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM room_analysis").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM design_history").fetchone()[0], 1)
            budgets = db.execute("SELECT remaining_budget FROM budgets WHERE room_id = ? ORDER BY id", (room_id,)).fetchall()
            self.assertEqual(budgets[0]["remaining_budget"], 6000)
            self.assertEqual(budgets[1]["remaining_budget"], 3750)
            palette = db.execute("SELECT id FROM color_palettes WHERE room_id = ?", (room_id,)).fetchone()
            history_id = db.execute("SELECT id FROM design_history WHERE room_id = ?", (room_id,)).fetchone()["id"]

        token = self.csrf("/rooms/{}/recommendations".format(room_id))
        response = self.client.post("/rooms/{}/recommendations".format(room_id), data={
            "csrf_token": token,
            "style": "Modern",
            "budget": "30000",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            from database import get_db
            history_ids = [row["id"] for row in get_db().execute(
                "SELECT id FROM design_history WHERE room_id = ? ORDER BY id", (room_id,)
            ).fetchall()]
        compare = self.client.get("/history/compare?a={}&b={}".format(*history_ids))
        self.assertEqual(compare.status_code, 200)
        self.assertIn(b"Compare design ideas", compare.data)

        token = self.csrf("/rooms/{}/palette".format(room_id))
        response = self.client.post("/rooms/{}/palette".format(room_id), data={
            "csrf_token": token,
            "palette_id": palette["id"],
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Favorite palettes", self.client.get("/history").data)

        token = self.csrf("/history")
        response = self.client.post("/history/{}/delete".format(history_id), data={
            "csrf_token": token,
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Modern", response.data)

    def test_non_finite_budget_is_rejected(self):
        self.register()
        token = self.csrf("/upload")
        self.client.post("/upload", data={
            "csrf_token": token,
            "room_name": "Budget test room",
            "room_type": "Living Room",
            "room_image": (io.BytesIO(self.image_bytes()), "room.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        with self.app.app_context():
            from database import get_db
            room_id = get_db().execute("SELECT id FROM rooms").fetchone()["id"]
        for bad_value in ("nan", "inf", "-inf", "-10"):
            token = self.csrf("/rooms/{}/budget".format(room_id))
            resp = self.client.post("/rooms/{}/budget".format(room_id), data={
                "csrf_token": token,
                "budget": bad_value,
            }, follow_redirects=True)
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"Enter a valid budget", resp.data)
            token = self.csrf("/rooms/{}/recommendations".format(room_id))
            resp = self.client.post("/rooms/{}/recommendations".format(room_id), data={
                "csrf_token": token,
                "style": "Modern",
                "budget": bad_value,
            }, follow_redirects=True)
            self.assertEqual(resp.status_code, 200)
            self.assertIn(b"Enter a valid budget", resp.data)

    @patch("app.generate_style_advice")
    def test_gemini_room_ideas_are_saved_and_shown(self, generate_advice):
        self.register()
        token = self.csrf("/upload")
        self.client.post("/upload", data={
            "csrf_token": token,
            "room_name": "Reading nook",
            "room_type": "Living Room",
            "room_image": (io.BytesIO(self.image_bytes()), "room.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        with self.app.app_context():
            from database import get_db
            room_id = get_db().execute("SELECT id FROM rooms").fetchone()["id"]

        generate_advice.return_value = {
            "overview": "A calm, uncluttered reading nook.",
            "recommendations": ["Keep the main walkway clear."],
            "layout_ideas": ["Place the reading chair near the natural light."],
            "priority_actions": ["Reuse the current chair before buying anything."],
            "budget_tips": ["Try a new cushion cover before replacing furniture."],
            "furniture": [{
                "name": "Side table",
                "description": "A compact table beside the chair.",
                "estimated_cost": 2500,
            }],
            "palette": [
                {"name": "Warm white", "hex": "#F4F0E7", "role": "Primary"},
                {"name": "Sage", "hex": "#8A9B86", "role": "Secondary"},
                {"name": "Clay", "hex": "#C7866B", "role": "Accent"},
                {"name": "Oak", "hex": "#B89468", "role": "Furniture"},
            ],
        }
        token = self.csrf("/rooms/{}/recommendations".format(room_id))
        response = self.client.post("/rooms/{}/recommendations".format(room_id), data={
            "csrf_token": token,
            "style": "Scandinavian",
            "budget": "20000",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Gemini room ideas", response.data)
        self.assertIn(b"Place the reading chair near the natural light.", response.data)
        self.assertIn(b"Try a new cushion cover before replacing furniture.", response.data)
        with self.app.app_context():
            from database import get_db
            saved = get_db().execute(
                "SELECT recommendations_json FROM design_recommendations WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            import json
            design = json.loads(saved["recommendations_json"])
            self.assertEqual(design["source"], "Gemini")
            self.assertEqual(design["priority_actions"][0], "Reuse the current chair before buying anything.")

    def test_invalid_upload_is_rejected_and_login_is_required(self):
        self.assertEqual(self.client.get("/dashboard").status_code, 302)
        self.register()
        token = self.csrf("/upload")
        response = self.client.post("/upload", data={
            "csrf_token": token,
            "room_name": "Not a photo",
            "room_type": "Bedroom",
            "room_image": (io.BytesIO(b"not an image"), "room.png"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"could not be read as a valid image", response.data)
        with self.app.app_context():
            from database import get_db
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM rooms").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
