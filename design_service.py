from services.budget_service import calculate_budget


STYLES = [
    "Modern",
    "Minimalist",
    "Traditional",
    "Luxury",
    "Scandinavian",
    "Contemporary",
]

STYLE_NOTES = {
    "Modern": "Use crisp silhouettes, purposeful lighting, and a restrained mix of materials.",
    "Minimalist": "Keep only useful pieces, prioritize clear circulation, and let open space breathe.",
    "Traditional": "Layer timeless forms, warm wood, classic textiles, and balanced symmetry.",
    "Luxury": "Elevate a few focal pieces with rich textures, considered lighting, and refined finishes.",
    "Scandinavian": "Pair pale timber, soft natural textiles, daylight, and calm functional forms.",
    "Contemporary": "Blend current shapes, tactile finishes, and a confident but edited accent.",
}

PALETTES = {
    "Modern": [
        {"name": "Soft Chalk", "hex": "#F2EFE8", "role": "Primary"},
        {"name": "Sage Leaf", "hex": "#91A595", "role": "Secondary"},
        {"name": "Ink", "hex": "#343A3A", "role": "Accent"},
        {"name": "Natural Oak", "hex": "#C49A6C", "role": "Furniture"},
    ],
    "Minimalist": [
        {"name": "Warm White", "hex": "#F7F4ED", "role": "Primary"},
        {"name": "Mushroom", "hex": "#D2C7B8", "role": "Secondary"},
        {"name": "Olive", "hex": "#697B61", "role": "Accent"},
        {"name": "Pale Ash", "hex": "#C8B99F", "role": "Furniture"},
    ],
    "Traditional": [
        {"name": "Ivory", "hex": "#F3EBDD", "role": "Primary"},
        {"name": "Muted Blue", "hex": "#879AA3", "role": "Secondary"},
        {"name": "Terracotta", "hex": "#B7654A", "role": "Accent"},
        {"name": "Walnut", "hex": "#72513D", "role": "Furniture"},
    ],
    "Luxury": [
        {"name": "Linen", "hex": "#EAE2D4", "role": "Primary"},
        {"name": "Deep Olive", "hex": "#58614D", "role": "Secondary"},
        {"name": "Brushed Brass", "hex": "#B59A62", "role": "Accent"},
        {"name": "Espresso", "hex": "#4D3D36", "role": "Furniture"},
    ],
    "Scandinavian": [
        {"name": "Snow", "hex": "#F5F5EF", "role": "Primary"},
        {"name": "Eucalyptus", "hex": "#A8B6A6", "role": "Secondary"},
        {"name": "Clay", "hex": "#D5A78F", "role": "Accent"},
        {"name": "Birch", "hex": "#D0B996", "role": "Furniture"},
    ],
    "Contemporary": [
        {"name": "Alabaster", "hex": "#F0EEE8", "role": "Primary"},
        {"name": "Dusty Blue", "hex": "#8D9CA3", "role": "Secondary"},
        {"name": "Ochre", "hex": "#C18B4A", "role": "Accent"},
        {"name": "Charcoal", "hex": "#414548", "role": "Furniture"},
    ],
}

FURNITURE_BY_ROOM = {
    "Living Room": ["Comfortable sofa", "Layered area rug", "Side table", "Warm floor lamp", "Low-maintenance plant"],
    "Bedroom": ["Supportive bed", "Bedside tables", "Layered curtains", "Soft reading light", "Textured bedding"],
    "Kitchen": ["Compact dining stools", "Task lighting", "Open shelving", "Washable runner", "Herb planters"],
    "Bathroom": ["Vanity storage", "Moisture-safe lighting", "Cotton towels", "Non-slip bath mat", "Humidity-friendly plant"],
    "Dining Room": ["Dining table", "Comfortable chairs", "Pendant light", "Sideboard", "Table centerpiece"],
    "Office Room": ["Ergonomic desk chair", "Functional desk", "Task lamp", "Cable organizer", "Focus-friendly plant"],
}


def build_design(room_type, style, analysis, available_budget):
    if style not in STYLES:
        raise ValueError("Choose one of the listed design styles.")
    palette = PALETTES[style]
    furniture = [
        {
            "name": item,
            "description": "Choose a well-sized, durable option that fits the room's circulation and your budget.",
            "estimated_cost": round(available_budget * (0.08 if index == 0 else 0.04), 2),
        }
        for index, item in enumerate(FURNITURE_BY_ROOM.get(room_type, FURNITURE_BY_ROOM["Living Room"]))
    ]
    budget = calculate_budget(available_budget)
    existing = (analysis or {}).get("existing_features", [])
    notes = [
        STYLE_NOTES[style],
        "Keep clear walkways and measure large pieces before purchasing.",
        "Build the scheme around the room's natural light and existing finishes.",
    ]
    if existing:
        notes.append("Consider retaining or reusing: {}.".format(", ".join(existing[:3])))
    return {
        "style": style,
        "overview": "{} design direction for a {}. {}".format(style, room_type.lower(), STYLE_NOTES[style]),
        "recommendations": notes,
        "palette": palette,
        "furniture": furniture,
        "budget": budget,
    }
