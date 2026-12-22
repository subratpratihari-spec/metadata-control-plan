
import os
import json
import base64
import requests

from dotenv import load_dotenv


# --------------------------------------------------
# 1. Load GitHub Configuration
# --------------------------------------------------

load_dotenv()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_OWNER = os.getenv("GITHUB_OWNER")
GITHUB_REPO = os.getenv("GITHUB_REPO")

BASE_URL = "https://api.github.com"

if not all([GITHUB_TOKEN, GITHUB_OWNER, GITHUB_REPO]):
    raise ValueError(
        "GitHub configuration missing. "
        "Please check GITHUB_TOKEN, GITHUB_OWNER and GITHUB_REPO in .env"
    )


# --------------------------------------------------
# 2. GitHub Authentication Headers
# --------------------------------------------------

def get_github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


# --------------------------------------------------
# 3. Create a New GitHub Branch
# --------------------------------------------------

def create_branch(branch_name, base_branch="dev"):

    # Get the latest commit SHA from the base branch
    url = (
        f"{BASE_URL}/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/git/ref/heads/{base_branch}"
    )

    response = requests.get(
        url,
        headers=get_github_headers(),
        timeout=30
    )

    response.raise_for_status()

    base_sha = response.json()["object"]["sha"]

    # Create a new branch
    url = (
        f"{BASE_URL}/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/git/refs"
    )

    payload = {
        "ref": f"refs/heads/{branch_name}",
        "sha": base_sha
    }

    response = requests.post(
        url,
        headers=get_github_headers(),
        json=payload,
        timeout=30
    )

    response.raise_for_status()

    return response.json()


# --------------------------------------------------
# 4. Upload JSON Contract to GitHub
# --------------------------------------------------

def upload_contract(branch_name, file_path, contract):

    content = base64.b64encode(
        json.dumps(contract, indent=2).encode("utf-8")
    ).decode("utf-8")

    url = (
        f"{BASE_URL}/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/contents/{file_path}"
    )

    payload = {
        "message": f"Add ingestion contract: {file_path}",
        "content": content,
        "branch": branch_name
    }

    response = requests.put(
        url,
        headers=get_github_headers(),
        json=payload,
        timeout=30
    )

    response.raise_for_status()

    return response.json()


# --------------------------------------------------
# 5. Create Pull Request
# --------------------------------------------------

def create_pull_request(title, body, head, base="dev"):

    url = (
        f"{BASE_URL}/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/pulls"
    )

    payload = {
        "title": title,
        "body": body,
        "head": head,
        "base": base
    }

    response = requests.post(
        url,
        headers=get_github_headers(),
        json=payload,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    print("Pull Request created successfully!")
    print("PR Number:", result["number"])
    print("PR URL:", result["html_url"])

    return result
