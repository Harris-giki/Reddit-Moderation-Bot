"""Enforcement — takes action on flagged submissions."""

from __future__ import annotations

from reddit_moderator.config import AppConfig
from reddit_moderator.logger import get_logger
from reddit_moderator.models.schemas import ModerationVerdict, SubmissionData
from reddit_moderator.reddit_client import RedditClient

log = get_logger(__name__)


class Enforcer:
    """Executes removal / queue / notification actions based on the verdict."""

    def __init__(self, config: AppConfig, reddit: RedditClient) -> None:
        self._config = config.enforcement
        self._reddit = reddit

    async def enforce(
        self,
        submission: SubmissionData,
        verdict: ModerationVerdict,
        flagged_categories: list[str],
        scores_summary: dict,
    ) -> str:
        """Execute enforcement actions. Returns a description of what was done."""
        if verdict == ModerationVerdict.ALLOW:
            return "allowed"

        if verdict == ModerationVerdict.QUEUE:
            reason = f"AI flagged: {', '.join(flagged_categories)}"
            await self._reddit.report_to_mod_queue(submission.post_id, reason)
            return f"queued ({reason})"

        # verdict == REMOVE
        actions: list[str] = []

        if self._config.remove_post:
            await self._reddit.remove_submission(submission.post_id)
            actions.append("removed")

        if self._config.lock_post:
            await self._reddit.lock_submission(submission.post_id)
            actions.append("locked")

        if self._config.leave_removal_comment:
            modmail_link = f"https://www.reddit.com/message/compose?to=/r/{submission.subreddit}"
            comment_body = self._config.removal_comment_template.format(
                categories=", ".join(flagged_categories),
                modmail_link=modmail_link,
            )
            await self._reddit.leave_comment(submission.post_id, comment_body)
            actions.append("commented")

        if self._config.send_modmail:
            subject = self._config.modmail_subject.format(post_id=submission.post_id)
            body = self._config.modmail_body.format(
                permalink=submission.permalink,
                author=submission.author,
                categories=", ".join(flagged_categories),
                scores=str(scores_summary),
                action=", ".join(actions),
            )
            await self._reddit.send_modmail(submission.subreddit, subject, body)
            actions.append("modmailed")

        if self._config.send_user_message and submission.author != "[deleted]":
            subject = self._config.user_message_subject.format(subreddit=submission.subreddit)
            body = self._config.user_message_body.format(
                author=submission.author,
                subreddit=submission.subreddit,
                categories=", ".join(flagged_categories),
            )
            await self._reddit.send_user_message(submission.author, subject, body)
            actions.append("user_messaged")

        action_str = ", ".join(actions) if actions else "removed"
        log.info("enforcement.done", post_id=submission.post_id, actions=action_str)
        return action_str
