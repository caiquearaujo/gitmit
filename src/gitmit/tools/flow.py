"""Flow tool for starting and finishing working branches."""

import sys

from git import GitCommandError
from pydantic import BaseModel
from rich.panel import Panel

from ..services.config import Services
from ..services.git import GitService
from ..utils.terminal import (
    display_error,
    display_info,
    display_success,
    display_warning,
)
from .commit import CommitSettings, CommitTool
from .versioning import VersioningTool

DEV_BRANCH = "dev"
MAIN_BRANCH = "main"
REMOTE = "origin"


class FlowError(Exception):
    """An expected failure, with a message ready to be displayed."""


class FlowStartSettings(BaseModel):
    branch: str


class FlowFinishSettings(BaseModel):
    push: bool = False
    no_main: bool = False
    keep: bool = False
    tag: bool = False
    force: bool = False
    mode: str | None = None
    brief: str | None = None


class FlowTool:
    """Flow tool for the whole life of a working branch, from and back to dev."""

    def __init__(self, git_service: GitService, services: Services):
        """Initialize the flow tool."""

        if not git_service.exists():
            raise ValueError("No git repository found.")

        self.git_service: GitService = git_service
        self.services: Services = services

    def start(self, settings: FlowStartSettings) -> None:
        """Create a local working branch from an updated dev."""
        try:
            self.__start(settings.branch)
        except (FlowError, GitCommandError) as e:
            self.__fail(e)

    def finish(self, settings: FlowFinishSettings) -> None:
        """Squash the current branch into dev and merge dev into main.

        Any failure before the end of the push restores all branches.
        """
        try:
            self.__finish(settings)
        except (FlowError, GitCommandError) as e:
            self.__fail(e)

    def __start(self, branch: str) -> None:
        self.__require_clean()

        if not self.git_service.isValidBranchName(branch):
            raise FlowError(f"Invalid branch name: {branch}.")

        if self.git_service.branchExists(branch):
            raise FlowError(f"Branch {branch} already exists.")

        self.__fetch()
        self.__require_syncable(DEV_BRANCH)

        self.git_service.checkout(DEV_BRANCH)
        self.__sync(DEV_BRANCH)
        self.git_service.createBranch(branch, track=False)

        display_success(f"Branch {branch} created from {DEV_BRANCH} (local only).")

    def __finish(self, settings: FlowFinishSettings) -> None:
        source = self.git_service.currentBranch()
        targets = [DEV_BRANCH] if settings.no_main else [DEV_BRANCH, MAIN_BRANCH]

        if source in ("", DEV_BRANCH, MAIN_BRANCH):
            raise FlowError("Checkout to the working branch you want to finish first.")

        if settings.tag and settings.no_main:
            raise FlowError("--tag requires the merge into main, remove --no-main.")

        if settings.push and not self.git_service.remoteExists(REMOTE):
            raise FlowError(f"Cannot push, remote {REMOTE} was not found.")

        self.__require_clean()
        tag = self.__resolve_tag(source) if settings.tag else None

        self.__fetch()

        for branch in targets:
            self.__require_syncable(branch)

        if self.git_service.isAncestor(source, DEV_BRANCH):
            raise FlowError(f"Branch {source} has no commits ahead of {DEV_BRANCH}.")

        display_info(
            Panel(
                (
                    f"Branch: [bold yellow]{source}[/bold yellow]\n"
                    f"Into: [bold yellow]{' → '.join(targets)}[/bold yellow]\n"
                    f"Tag: [bold yellow]{tag or 'No'}[/bold yellow]\n"
                    f"Push: [bold yellow]{'Yes' if settings.push else 'No'}[/bold yellow]"
                ),
                title="Flow Finish",
            )
        )

        snapshot = {branch: self.git_service.commitOf(branch) for branch in targets}
        refs = targets + ([f"refs/tags/{tag}"] if tag else [])

        try:
            self.__squash(source, settings)

            if not settings.no_main:
                self.__merge_into_main()

            if tag:
                self.git_service.createTag(tag, f"Release version {tag}")

            if settings.push:
                display_info(f"Pushing {', '.join(refs)} to {REMOTE}...")
                self.git_service.pushAtomic(refs, REMOTE)
        except BaseException:
            # BaseException because Ctrl+C reaches here as SystemExit
            self.__rollback(source, snapshot, tag)
            raise

        self.git_service.checkout(DEV_BRANCH)

        if settings.push and not settings.keep:
            self.git_service.deleteBranch(source)
            display_info(f"Deleted local branch {source}.")

        if not settings.push:
            display_info(
                (
                    f"Nothing was pushed and {source} was kept. To push, use "
                    f"'git push --atomic {REMOTE} {' '.join(refs)}'."
                )
            )

        display_success(f"Successfully finished {source} into {' → '.join(targets)}.")

    def __squash(self, source: str, settings: FlowFinishSettings) -> None:
        display_info(f"Squashing {source} into {DEV_BRANCH}...")
        self.git_service.checkout(DEV_BRANCH)
        self.__sync(DEV_BRANCH)

        try:
            self.git_service.mergeSquash(source)
        except GitCommandError as e:
            raise self.__conflict_error(e, DEV_BRANCH, source) from e

        if not self.git_service.hasChanges():
            raise FlowError(f"All changes of {source} are already in {DEV_BRANCH}.")

        message = CommitTool(
            self.git_service,
            services=self.services,
            settings=CommitSettings(
                force=settings.force, mode=settings.mode, brief=settings.brief
            ),
        ).build_message()

        if message is None:
            raise FlowError("Finish aborted.")

        self.git_service.commitStaged(message)

    def __merge_into_main(self) -> None:
        display_info(f"Merging {DEV_BRANCH} into {MAIN_BRANCH}...")
        self.git_service.checkout(MAIN_BRANCH)
        self.__sync(MAIN_BRANCH)

        try:
            self.git_service.merge(DEV_BRANCH)
        except GitCommandError as e:
            raise self.__conflict_error(e, MAIN_BRANCH, DEV_BRANCH) from e

    def __conflict_error(
        self, error: GitCommandError, incoming: str, target: str
    ) -> Exception:
        """Describe a merge conflict, or give back the error when it is not one.

        Args:
            error (GitCommandError): The error raised by the merge.
            incoming (str): The branch to merge to solve the conflict.
            target (str): The branch where the conflict should be solved.
        """
        files = self.git_service.conflictedFiles()

        if not files:
            return error

        return FlowError(
            f"Conflict in: {', '.join(files)}. "
            f"Merge {incoming} into {target}, solve it there and finish again."
        )

    def __rollback(self, source: str, snapshot: dict[str, str], tag: str | None):
        display_warning("Restoring branches...")

        try:
            self.git_service.resetMerge()
            self.git_service.checkout(source)

            for branch, commit in snapshot.items():
                self.git_service.moveBranch(branch, commit)

            if tag and self.git_service.tagExists(tag):
                self.git_service.deleteTag(tag)
        except GitCommandError as e:
            commits = ", ".join(f"{b} was at {c}" for b, c in snapshot.items())
            display_error(f"Cannot restore everything, do it manually: {commits}. {e}")

    def __resolve_tag(self, source: str) -> str:
        version = source.rsplit("/", 1)[-1]

        if not VersioningTool.is_valid_semver(version):
            raise FlowError(f"Cannot get a SemVer version from branch {source}.")

        if self.git_service.tagExists(version):
            raise FlowError(f"Tag {version} already exists.")

        return version

    def __require_clean(self) -> None:
        if self.git_service.hasChanges():
            raise FlowError("There are uncommitted changes. Commit or stash them.")

    def __fetch(self) -> None:
        if self.git_service.remoteExists(REMOTE):
            display_info(f"Fetching {REMOTE}...")
            self.git_service.fetch(REMOTE)

    def __require_syncable(self, branch: str) -> None:
        """Require a local branch that did not diverge from its remote one."""
        if not self.git_service.branchExists(branch):
            raise FlowError(f"Local branch {branch} was not found.")

        remote = f"{REMOTE}/{branch}"

        if not self.git_service.remoteBranchExists(branch, REMOTE):
            return

        if not self.git_service.isAncestor(
            branch, remote
        ) and not self.git_service.isAncestor(remote, branch):
            raise FlowError(f"Branches {branch} and {remote} have diverged.")

    def __sync(self, branch: str) -> None:
        """Fast-forward the current branch to its already fetched remote one."""
        if self.git_service.remoteBranchExists(branch, REMOTE):
            self.git_service.fastForward(f"{REMOTE}/{branch}")

    def __fail(self, error: Exception) -> None:
        display_error(str(error))
        sys.exit(1)
