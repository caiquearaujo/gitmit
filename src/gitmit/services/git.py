"""Git service."""

from typing import TYPE_CHECKING

from git import (
    Git,
    GitCommandError,
    InvalidGitRepositoryError,
    NoSuchPathError,
    Repo,
)

if TYPE_CHECKING:
    from git.remote import Remote
    from git.util import IterableList


class GitService:
    """GitService is a class that provides a service for Git repositories.

    Args:
        path (str): The path to the Git repository.
        require_repo (bool): Whether to require an existing Git repository.
    """

    repo: Repo | None
    path: str
    git: Git

    def __init__(self, path: str, require_repo: bool = True):
        """Initialize the GitService class.

        Args:
            path (str): The path to the Git repository.
            require_repo (bool): Whether to require an existing Git repository.
        """
        self.path = path
        self.repo = None

        if require_repo:
            self.repo = GitService.buildRepo(path)
            self.git = self.repo.git

    def getRepo(self) -> Repo | None:
        """Get the Git repository.

        Returns:
            Repo: The Git repository or None if not initialized.
        """
        return self.repo

    def init(self) -> None:
        """Initialize the Git repository."""
        self.repo = Repo.init(self.path)
        self.git = self.repo.git

    def exists(self) -> bool:
        """Check if the Git repository exists.

        Returns:
            bool: True if the Git repository exists, False otherwise.
        """
        return self.repo is not None

    def getPath(self) -> str:
        """Get the path to the Git repository.

        Returns:
            str: The path to the Git repository.
        """
        if self.repo is None:
            return self.path

        return str(self.repo.working_dir)

    def commit(self, message: str) -> None:
        """Commit the changes.

        Args:
            message (str): A commit message.
        """
        self.git.add("--all")
        self.git.commit("-m", message)

    def commitStaged(self, message: str) -> None:
        """Commit only what is already staged.

        Args:
            message (str): A commit message.
        """
        self.git.commit("-m", message)

    def currentBranch(self) -> str:
        """Get the current branch.

        Returns:
            str: The current branch.
        """
        return str(self.git.branch("--show-current"))

    def createBranch(
        self, branch: str, origin: str = "origin", track: bool = True
    ) -> None:
        """Create a new branch.

        Args:
            branch (str): The name of the branch.
            origin (str): The name of the remote.
            track (bool): Whether to track the branch.
        """
        if track:
            self.git.checkout("-b", branch)
            self.git.push("-u", origin, branch)
        else:
            self.git.checkout("-b", branch)

    def remote(self, url: str, name: str = "origin") -> None:
        """Add a remote to the Git repository.

        Args:
            url (str): The URL of the remote.
            name (str): The name of the remote.
        """
        self.git.remote("add", name, url)

    def remoteExists(self, name: str) -> bool:
        if self.repo is None:
            return False

        remotes: "IterableList[Remote]" = self.repo.remotes
        return name in [remote.name for remote in remotes]

    def pushTo(
        self, branch: str, origin: str = "origin", upstream: bool = True
    ) -> None:
        """Push the changes to the remote.

        Args:
            branch (str): The branch to push the changes to.
            origin (str): The name of the remote.
            upstream (bool): Whether to push the changes to the upstream branch.
        """
        if upstream:
            self.git.push("-u", origin, branch)
        else:
            self.git.push(origin, branch)

    def renameTo(self, new: str) -> None:
        """Rename the current branch to a new name.

        Args:
            new (str): The new name of the branch.
        """
        self.git.branch("-M", new)

    def hasChanges(self) -> bool:
        """Check if there are changes to the repository.

        Returns:
            bool: True if there are changes, False otherwise.
        """
        return self.git.status("--porcelain") != ""

    def checkout(self, branch: str) -> None:
        """Checkout to a branch.

        Args:
            branch (str): The name of the branch to checkout.
        """
        self.git.checkout(branch)

    def pull(self, remote: str = "origin", branch: str | None = None) -> str:
        """Pull changes from the remote repository.

        Args:
            remote (str): The name of the remote (default: origin).
            branch (str): The name of the branch to pull (default: current branch).

        Returns:
            str: The output from the pull command.
        """
        if branch:
            return str(self.git.pull(remote, branch))

        return str(self.git.pull(remote))

    def merge(self, branch: str) -> None:
        """Merge a branch into the current branch.

        Args:
            branch (str): The name of the branch to merge.
        """
        self.git.merge(branch, "--no-ff")

    def mergeSquash(self, branch: str) -> None:
        """Stage all changes of a branch into the current one, without committing.

        Args:
            branch (str): The name of the branch to squash.
        """
        self.git.merge("--squash", branch)

    def fastForward(self, ref: str) -> None:
        """Fast-forward the current branch, failing when it is not possible.

        Args:
            ref (str): The reference to move forward to.
        """
        self.git.merge("--ff-only", ref)

    def conflictedFiles(self) -> list[str]:
        """Get the files with unsolved merge conflicts.

        Returns:
            list[str]: The path of each file.
        """
        return self.git.diff("--name-only", "--diff-filter=U").splitlines()

    def resetMerge(self) -> None:
        """Discard an unfinished merge, refusing to lose other local changes."""
        self.git.reset("--merge")

    def fetch(self, remote: str = "origin") -> None:
        """Fetch a remote.

        Args:
            remote (str): The name of the remote (default: origin).
        """
        self.git.fetch(remote)

    def isValidBranchName(self, branch: str) -> bool:
        """Check if git accepts the name for a branch.

        Args:
            branch (str): The name to check.

        Returns:
            bool: True if the name is valid, False otherwise.
        """
        return self.__succeeds("check-ref-format", "--branch", branch)

    def branchExists(self, branch: str) -> bool:
        """Check if a local branch exists.

        Args:
            branch (str): The name of the branch.

        Returns:
            bool: True if the branch exists, False otherwise.
        """
        return self.__succeeds(
            "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"
        )

    def remoteBranchExists(self, branch: str, remote: str = "origin") -> bool:
        """Check if a remote branch is known locally, as of the last fetch.

        Args:
            branch (str): The name of the branch.
            remote (str): The name of the remote (default: origin).

        Returns:
            bool: True if the branch exists, False otherwise.
        """
        return self.__succeeds(
            "show-ref", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}"
        )

    def isAncestor(self, ancestor: str, ref: str) -> bool:
        """Check if a reference already contains another one.

        Args:
            ancestor (str): The reference that should be contained.
            ref (str): The reference that should contain it.

        Returns:
            bool: True if ref contains ancestor, False otherwise.
        """
        return self.__succeeds("merge-base", "--is-ancestor", ancestor, ref)

    def commitOf(self, branch: str) -> str:
        """Get the commit hash a local branch points to.

        Args:
            branch (str): The name of the branch.

        Returns:
            str: The commit hash.
        """
        return str(self.git.rev_parse("--verify", f"refs/heads/{branch}"))

    def moveBranch(self, branch: str, commit: str) -> None:
        """Point a branch that is not checked out to another commit.

        Args:
            branch (str): The name of the branch.
            commit (str): The commit hash.
        """
        self.git.branch("-f", branch, commit)

    def deleteBranch(self, branch: str) -> None:
        """Delete a local branch, even when git does not see it as merged.

        Args:
            branch (str): The name of the branch.
        """
        self.git.branch("-D", branch)

    def pushAtomic(self, refs: list[str], remote: str = "origin") -> None:
        """Push many references at once: all are accepted, or none.

        Args:
            refs (list[str]): The branches and tags to push.
            remote (str): The name of the remote (default: origin).
        """
        self.git.push("--atomic", "-u", remote, *refs)

    def __succeeds(self, *command: str) -> bool:
        """Run a git command that answers with its exit code.

        Raises:
            GitCommandError: If git failed instead of answering.
        """
        try:
            self.git.execute(["git", *command])
            return True
        except GitCommandError as e:
            if e.status == 1 or command[0] == "check-ref-format":
                return False

            raise

    def tagExists(self, tag_name: str) -> bool:
        """Check if a tag exists.

        Args:
            tag_name (str): The name of the tag.

        Returns:
            bool: True if tag exists, False otherwise.
        """
        try:
            self.git.rev_parse(tag_name)
            return True
        except Exception:
            return False

    def createTag(self, tag_name: str, message: str | None = None) -> None:
        """Create a new tag.

        Args:
            tag_name (str): The name of the tag.
            message (str): Optional message for annotated tag.
        """
        if message:
            self.git.tag("-a", tag_name, "-m", message)
        else:
            self.git.tag(tag_name)

    def deleteTag(self, tag_name: str) -> None:
        """Delete a local tag.

        Args:
            tag_name (str): The name of the tag to delete.
        """
        self.git.tag("-d", tag_name)

    def deleteRemoteTag(self, tag_name: str, remote: str = "origin") -> None:
        """Delete a remote tag.

        Args:
            tag_name (str): The name of the tag to delete.
            remote (str): The name of the remote (default: origin).
        """
        self.git.push(remote, "--delete", f":refs/tags/{tag_name}")

    def pushTag(self, tag_name: str, remote: str = "origin") -> None:
        """Push a tag to remote.

        Args:
            tag_name (str): The name of the tag to push.
            remote (str): The name of the remote (default: origin).
        """
        self.git.push(remote, tag_name)

    @staticmethod
    def buildRepo(target: str) -> Repo:
        """Build the Git repository.

        Args:
            target (str): The path to the Git repository.

        Returns:
            Repo: The Git repository.

        Raises:
            ValueError: If the path is not a valid Git repository.
        """
        try:
            return Repo(target, search_parent_directories=True)
        except (InvalidGitRepositoryError, NoSuchPathError):
            raise RuntimeError(f"You must have a git repository on path '{target}'.")
