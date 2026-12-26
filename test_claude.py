from dotenv import load_dotenv
from anthropic import Anthropic
import os

load_dotenv()

client = Anthropic(
    api_key=os.getenv("ANTHROPIC_API_KEY")
)

try:
    response = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=50,
        messages=[
            {"role": "user", "content": "Reply with: Cecilia connected successfully."}
        ]
    )

    print("SUCCESS: Connected to Anthropic API!")
    print(response.content[0].text)

except Exception as e:
    print("CONNECTION FAILED:")
    print(type(e).__name__, str(e))