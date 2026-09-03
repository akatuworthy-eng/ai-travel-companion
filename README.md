# AI Travel Companion

An AI-powered travel planning assistant built with FastAPI. Generate detailed day-by-day itineraries for any destination based on your interests.

## Features

- Clean, responsive web interface for planning trips
- POST `/itinerary` API endpoint for programmatic access
- Smart interest matching from comma-separated keywords
- **AI mode**: when `OPENAI_API_KEY` is set, generates itineraries using GPT-4o-mini
- **Fallback mode**: always works without an API key -- produces deterministic itineraries from a built-in activity bank tagged by interest (food, nature, history, shopping, nightlife)

## Quick Start

```bash
# Clone and set up
git clone https://github.com/akatuworthy-eng/ai-travel-companion.git
cd ai-travel-companion
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the server
uvicorn main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

## API Usage

```bash
curl -X POST http://127.0.0.1:8000/itinerary \
  -H "Content-Type: application/json" \
  -d '{"destination": "Kyoto, Japan", "days": 3, "interests": "food, history, nature"}'
```

Response:

```json
{
  "itinerary": "Travel Itinerary for Kyoto, Japan (3 days)\n\nDay 1\n  Morning: ...\n  Afternoon: ...\n  Evening: ...\n..."
}
```

## Enabling AI Mode

Set your OpenAI API key as an environment variable:

```bash
export OPENAI_API_KEY="sk-..."
```

When the key is present, the app calls GPT-4o-mini to generate itineraries. If the key is missing or the API call fails, it falls back to the built-in activity bank seamlessly -- you always get a result.

## Running Tests

```bash
pip install pytest
pytest tests/
```

## License

MIT
