from dotenv import load_dotenv
from google import genai


def list_available_models():
    # Load the API key from the .env file
    load_dotenv()

    try:
        # Initialize the client
        client = genai.Client()

        print("Successfully authenticated!")
        print("\nAvailable Models:")
        print("-" * 40)

        # Iterate through models and print their names
        # The modern SDK uses model.name
        for model in client.models.list():
            print(f"- {model.name}")

    except Exception as e:
        print(f"Authentication or API Error: {e}")


if __name__ == "__main__":
    list_available_models()
