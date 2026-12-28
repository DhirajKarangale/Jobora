
import os
import json
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get API key
api_key = os.getenv("LLM_API_KEY")

if not api_key:
    raise ValueError("LLM_API_KEY not found in environment variables.")

# BazaarLink API configuration
url = "https://api.bazaarlink.ai/v1/chat/completions"

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json",

    # Prevent automatic fallback to paid usage
    "X-Free-Fallback": "false"
}

data = {
    "model": "auto:free",
    "messages": [
        {
            "role": "user",
            "content": "Tell me a joke."
        }
    ],
    "max_tokens": 1000,
    "temperature": 0.7,
    "stream": False
}

try:
    print("\nCalling BazaarLink API...\n")

    response = requests.post(
        url,
        headers=headers,
        json=data,
        timeout=120
    )

    response.raise_for_status()

    # Parse complete response
    result = response.json()

    print("=" * 60)
    print("FULL API RESPONSE")
    print("=" * 60)

    print(json.dumps(result, indent=4, ensure_ascii=False))

    print("\n" + "=" * 60)
    print("LLM RESPONSE")
    print("=" * 60)

    print(result["choices"][0]["message"]["content"])

    print("\n" + "=" * 60)
    print("TOKEN USAGE")
    print("=" * 60)

    print(json.dumps(result.get("usage", {}), indent=4))

except requests.exceptions.RequestException as e:
    print(f"\nAPI Request Error: {e}")

    if e.response is not None:
        print("Response:", e.response.text)

except (KeyError, ValueError) as e:
    print(f"\nResponse Parsing Error: {e}")
