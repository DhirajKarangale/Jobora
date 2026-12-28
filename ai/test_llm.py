
import os
import json
import time
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get API key
api_key = os.getenv("LLM_API_KEY")

if not api_key:
    raise ValueError("LLM_API_KEY not found in environment variables.")

# AI Horde API configuration
BASE_URL = "https://aihorde.net/api"

headers = {
    "apikey": api_key,
    "Client-Agent": "jobora:1.0.0:developer",
    "Content-Type": "application/json"
}

# Generation payload
data = {
    "prompt": "Tell me a joke.",
    "params": {
        "max_length": 200,
        "temperature": 0.7,
        "top_p": 0.9,
        "rep_pen": 1.1
    },
    "models": [],
    "trusted_workers": False,
    "dry_run": False
}


try:
    print("\nSubmitting request to AI Horde...\n")

    # Submit generation request
    response = requests.post(
        f"{BASE_URL}/v2/generate/text/async",
        headers=headers,
        json=data,
        timeout=60
    )

    response.raise_for_status()
    result = response.json()

    print("=" * 60)
    print("SUBMISSION RESPONSE")
    print("=" * 60)
    print(json.dumps(result, indent=4))

    request_id = result["id"]

    print(f"\nRequest ID: {request_id}")
    print("\nWaiting for generation...")

    # Poll for completion
    while True:
        status_response = requests.get(
            f"{BASE_URL}/v2/generate/text/status/{request_id}",
            headers=headers,
            timeout=60
        )

        status_response.raise_for_status()
        status = status_response.json()

        print(
            f"\rWaiting: {status.get('waiting', 0)} | "
            f"Processing: {status.get('processing', 0)} | "
            f"Finished: {status.get('finished', 0)}",
            end="",
            flush=True
        )

        if status.get("faulted"):
            print("\n\nGeneration failed!")
            print(json.dumps(status, indent=4))
            break

        if status.get("done"):
            print("\n\nGeneration completed!")
            break

        time.sleep(3)

    # Print complete response
    print("\n" + "=" * 60)
    print("FULL API RESPONSE")
    print("=" * 60)

    print(json.dumps(status, indent=4, ensure_ascii=False))

    # Extract generated text
    print("\n" + "=" * 60)
    print("LLM RESPONSE")
    print("=" * 60)

    generations = status.get("generations", [])

    if generations:
        for index, generation in enumerate(generations, start=1):
            print(f"\nGeneration {index}:")
            print(generation.get("text", "No text returned."))

            print(f"\nModel: {generation.get('model')}")
            print(f"Worker: {generation.get('worker_name')}")
    else:
        print("No generations returned.")

except requests.exceptions.RequestException as e:
    print(f"\nAPI Request Error: {e}")

    if e.response is not None:
        print("Response:", e.response.text)

except (KeyError, ValueError) as e:
    print(f"\nResponse Parsing Error: {e}")
