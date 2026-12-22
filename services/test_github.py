
from dotenv import load_dotenv
from github_pr_service import create_pull_request

load_dotenv()

# Pull Request details
title = "Add GitHub PR automation service"

body = """
## Summary
- Added GitHub PR automation service.
- Implemented automated Pull Request creation.
- Added repository integration testing.

## Testing
- GitHub API connectivity verified.
"""

head = "feature/customer-contract"
base = "dev"

# Create Pull Request
result = create_pull_request(
    title=title,
    body=body,
    head=head,
    base=base
)

if result:
    print("\nPR creation completed!")
    print("PR Number:", result.get("number"))
    print("PR URL:", result.get("html_url"))
else:
    print("\nPR creation failed. Check the error above.")
