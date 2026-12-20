from database import get_db


def get_user_by_email(email):
    return get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def get_room(room_id, user_id):
    return get_db().execute(
        "SELECT * FROM rooms WHERE id = ? AND user_id = ?", (room_id, user_id)
    ).fetchone()


def get_room_data(room_id):
    db = get_db()
    return {
        "analysis": db.execute(
            "SELECT * FROM room_analysis WHERE room_id = ? ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone(),
        "recommendation": db.execute(
            "SELECT * FROM design_recommendations WHERE room_id = ? ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone(),
        "palette": db.execute(
            "SELECT * FROM color_palettes WHERE room_id = ? ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone(),
        "furniture": db.execute(
            "SELECT * FROM furniture_recommendations WHERE room_id = ? ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone(),
        "budget": db.execute(
            "SELECT * FROM budgets WHERE room_id = ? ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone(),
    }
