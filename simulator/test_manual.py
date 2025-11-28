import requests
import time
import threading

BASE_URL = "http://127.0.0.1:5000/api"

def test_api():
    # Wait for server to start (manual check usually, but here we assume it's running or we just test logic)
    # Since I cannot easily run the server in background and test it in same session reliably without detached process tools,
    # I will rely on unit tests or 'app.test_client()'.
    pass

if __name__ == "__main__":
    print("Use app.test_client() for testing.")
