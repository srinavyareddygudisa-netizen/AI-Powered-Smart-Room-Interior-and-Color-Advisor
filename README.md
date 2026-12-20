# Room & Root — AI-Powered Smart Room Interior & Color Advisor

A Flask application for private room projects, Gemini-assisted room observations, interior style ideas, palettes, furniture prompts, budget estimates, and saved design history.

## Requirements

- Python 3.10 or newer
- A Google Gemini API key for photo-specific AI analysis (optional; demo guidance is clearly labeled when it is not configured)

## Install and run (Windows PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `SECRET_KEY` to a long random value and `GEMINI_API_KEY` to your Google AI Studio key. Keep the key only in `.env`; never put it in browser JavaScript or commit `.env`. `GEMINI_MODEL` can optionally select a model supported by your key. Then start the app:

```powershell
.\.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000>. The SQLite database and private image storage are created automatically under `instance\`. With a valid Gemini API key and network access, upload a room photo, open **Choose a style**, set your INR budget, and select **Generate ideas**. Gemini uses the photo and saved room observations to generate a design overview, layout suggestions, prioritized actions, budget-saving tips, furniture ideas, and a color palette. The generated plan is saved and can be revisited. If the key is missing or Gemini is unavailable, the app clearly uses built-in guidance instead.

## Workflow

Register or log in, add a room name/type/photo (JPG/PNG, maximum 8 MB), review the analysis, choose a style and budget, and explore the saved recommendations, palette, furniture list, budget breakdown, and concept board. Manage projects from **My rooms** and revisit saved styles/favorite palettes from **Design history**.

The concept board is a visual style illustration, not a generated image of the uploaded room. Costs are approximate planning estimates. Gemini image analysis/recommendations require an API key and network access.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
