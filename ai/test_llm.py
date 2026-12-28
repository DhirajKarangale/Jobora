
import requests
import json

url = "https://api.routeway.ai/v1/models"

try:
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    result = response.json()

    print("=" * 60)
    print("AVAILABLE ROUTEWAY MODELS")
    print("=" * 60)

    for model in result.get("data", []):
        model_id = model.get("id", "")

        print(f"\nModel: {model_id}")
        print(f"Name: {model.get('name')}")
        print(f"Context: {model.get('context_length')}")
        print(f"Pricing: {json.dumps(model.get('pricing', {}))}")

        if ":free" in model_id:
            print("Free model: YES")

        print("-" * 50)

except requests.exceptions.RequestException as e:
    print("API Error:", e)
    if e.response is not None:
        print(e.response.text)
