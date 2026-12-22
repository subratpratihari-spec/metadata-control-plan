
import os
import requests
from dotenv import load_dotenv

load_dotenv()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_OWNER = os.getenv("GITHUB_OWNER")
GITHUB_REPO = os.getenv("GITHUB_REPO")

BASE_URL = "https://api.github.com"


def create_pull_request(title, body, head, base):

    url = (
        f"{BASE_URL}/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/pulls"
    )

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    payload = {
        "title": title,
        "body": body,
        "head": head,
        "base": base
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=30
    )

    if response.status_code == 201:
        result = response.json()
        print("Pull Request created successfully!")
        print("PR Number:", result["number"])
        print("PR URL:", result["html_url"])
        return result

    print("PR creation failed:", response.status_code)
    print(response.text)
    return None
