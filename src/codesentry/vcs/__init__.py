"""Version-control integration: unified-diff parsing and GitHub pull requests."""

from codesentry.vcs.diff import ChangedFile, parse_unified_diff, restrict_to_diff
from codesentry.vcs.github import GitHubError, PullRequestRef, GitHubClient

__all__ = [
    "ChangedFile",
    "GitHubClient",
    "GitHubError",
    "PullRequestRef",
    "parse_unified_diff",
    "restrict_to_diff",
]
