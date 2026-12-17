"""Database tables for the platform: accounts, sessions, watches, sync state,
profiles, issue cards, daily picks and recommendation logs.

Types stay portable (no Postgres-only columns) so tests can run on SQLite.
Production runs on Postgres; migrations live in packages/platform/migrations.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Table,
    TypeDecorator,
    UniqueConstraint,
    func,
    literal_column,
    text,
)
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Every text column drops NUL characters, which PostgreSQL cannot store.
from issueradar.storage.types import SafeString as String
from issueradar.storage.types import SafeText as Text


def database_url(url: str) -> str:
    """Hosting services hand out postgres:// or postgresql:// URLs; SQLAlchemy needs
    the driver named (psycopg 3, which also does async)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Always hands back timezone-aware UTC datetimes, also on SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware UTC")
        return value

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


# BIGINT on Postgres, but SQLite only auto-increments INTEGER primary keys.
BigId = BigInteger().with_variant(Integer(), "sqlite")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    handle: Mapped[str] = mapped_column(String(100))
    name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    # "user" or "admin". Admins are the GitHub logins in FIRSTPR_ADMIN_LOGINS.
    role: Mapped[str] = mapped_column(String(20), default="user")
    # Sum of xp_transactions, kept here so pages never add it up.
    xp: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    github: Mapped[GitHubAccount] = relationship(back_populates="user", lazy="joined")


class GitHubAccount(Base):
    __tablename__ = "github_accounts"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    login: Mapped[str] = mapped_column(String(100))
    # Encrypted with Fernet (see crypto.py). Never logged, never sent to the browser.
    access_token: Mapped[bytes] = mapped_column(LargeBinary)
    access_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    refresh_token: Mapped[bytes | None] = mapped_column(LargeBinary)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # "connected" or "reconnect_needed".
    status: Mapped[str] = mapped_column(String(20), default="connected")
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="github", lazy="joined")


class Session(Base):
    __tablename__ = "sessions"

    # SHA-256 of the cookie value. The cookie value itself is never stored.
    id_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    user_agent: Mapped[str | None] = mapped_column(String(200))


class Watch(Base):
    """A repo one user follows. Who watches what decides which token syncs it."""

    __tablename__ = "watches"
    __table_args__ = (UniqueConstraint("user_id", "repo_full_name"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    repo_full_name: Mapped[str] = mapped_column(String(200), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CatalogueRepo(Base):
    """A repo in the shared catalogue, synced with the app's own token."""

    __tablename__ = "catalogue_repos"

    full_name: Mapped[str] = mapped_column(String(200), primary_key=True)
    # "pack" (from a starter pack) or "admin" (added by hand).
    source: Mapped[str] = mapped_column(String(20))
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Set when the repo's maintainers opted out with .github/firstpr.yml.
    opted_out_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    opt_out_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class RepoProfile(Base):
    """One repo as the last sync saw it, for its page: header, health parts, commits.

    Written by the worker after each sync, from the engine's own copy; the page
    never asks GitHub.
    """

    __tablename__ = "repo_profiles"

    full_name: Mapped[str] = mapped_column(String(200), primary_key=True)
    description: Mapped[str | None] = mapped_column(Text)
    html_url: Mapped[str | None] = mapped_column(String(500))
    language: Mapped[str | None] = mapped_column(String(100))
    stars: Mapped[int] = mapped_column(Integer, default=0)
    forks: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # Health 0-100 and its parts 0-1 (None: not enough data), as the engine computed them.
    health: Mapped[int | None] = mapped_column(Integer)
    health_parts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    health_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    facts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tooling: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Commits a week, oldest first; None while GitHub has not counted them.
    weekly_commits: Mapped[list[int] | None] = mapped_column(JSON)
    health_computed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class RepoSync(Base):
    """The last sync of each repo, for the admin page."""

    __tablename__ = "repo_syncs"

    full_name: Mapped[str] = mapped_column(String(200), primary_key=True)
    # "app" (installation token) or "user" (the one watcher's own token).
    token_kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20))  # synced, archived, failed, paused
    note: Mapped[str | None] = mapped_column(String(500))
    open_issues: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WebhookEvent(Base):
    """A delivery from GitHub, kept until the worker has handled it."""

    __tablename__ = "webhook_events"

    delivery_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event: Mapped[str] = mapped_column(String(50))
    action: Mapped[str | None] = mapped_column(String(50))
    repo_full_name: Mapped[str | None] = mapped_column(String(200))
    sender_github_id: Mapped[int | None] = mapped_column(BigInteger)
    payload: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    result: Mapped[str | None] = mapped_column(String(200))


class Profile(Base):
    """What a user told us in onboarding. One row per user, made on first save."""

    __tablename__ = "profiles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # The engine's tiers: beginner, intermediate or pro.
    level: Mapped[str] = mapped_column(String(20), default="beginner")
    # Starter pack keys. Empty means every repo in the catalogue.
    packs: Mapped[list[str]] = mapped_column(JSON, default=list)
    # IANA name from the browser, so "today" means the user's own day.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    onboarded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Whether the profile can be seen by people who are not signed in (Step 8).
    public: Mapped[bool] = mapped_column(Boolean, default=False)
    # Weights and filters the user tuned (firstpr_platform.preferences). Empty: defaults.
    prefs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # "light" or "dark" from the theme switch. None: follow the system setting.
    theme: Mapped[str | None] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class UserSkill(Base):
    __tablename__ = "user_skills"
    __table_args__ = (UniqueConstraint("user_id", "kind", "name"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # languages, frameworks, domains
    name: Mapped[str] = mapped_column(String(50))
    level: Mapped[str] = mapped_column(String(20))  # learning, medium, strong


class IssueCard(Base):
    """One open issue with the engine's verdicts, written by the worker after each sync.

    The API reads only this table, so a page never runs the engine over the
    whole catalogue. Fit is per user and is worked out on top of it.
    """

    __tablename__ = "issue_cards"
    __table_args__ = (UniqueConstraint("repo_full_name", "number"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    repo_full_name: Mapped[str] = mapped_column(String(200), index=True)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500))
    labels: Mapped[list[str]] = mapped_column(JSON, default=list)
    repo_description: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(100))
    languages: Mapped[list[str]] = mapped_column(JSON, default=list)
    frameworks: Mapped[list[str]] = mapped_column(JSON, default=list)
    domains: Mapped[list[str]] = mapped_column(JSON, default=list)
    # File paths named in the issue body; they decide the language when present.
    paths: Mapped[list[str]] = mapped_column(JSON, default=list)
    stars: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    availability: Mapped[str] = mapped_column(String(20), index=True)
    availability_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    tier: Mapped[str] = mapped_column(String(20))
    difficulty_score: Mapped[int] = mapped_column(Integer, default=0)
    time_bucket: Mapped[str] = mapped_column(String(30))
    issue_type: Mapped[str] = mapped_column(String(20))
    difficulty_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    discussion_first: Mapped[bool] = mapped_column(Boolean, default=False)
    health: Mapped[int | None] = mapped_column(Integer)
    health_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Health's numbers: reply_median_days, reply_samples, outside_prs_accepted,
    # outside_prs_decided, pushed_at (ISO). Empty until the repo is enriched.
    repo_facts: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict)
    # How to install and test the repo, and its guide's rules (issueradar engine.tooling).
    repo_tooling: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict)
    checklist: Mapped[list[str]] = mapped_column(JSON, default=list)
    repo_notes: Mapped[str | None] = mapped_column(Text)
    # When the issue last changed in a way people care about (new activity, claimed).
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    refreshed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


ACTIVE = "active"


class HiddenIssue(Base):
    """An issue one user dismissed (for good) or snoozed (until a date).

    Hidden issues leave that user's Explore list and daily picks; nobody else is affected.
    """

    __tablename__ = "hidden_issues"
    __table_args__ = (UniqueConstraint("user_id", "card_id", name="uq_hidden_issues_user_card"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("issue_cards.id", ondelete="CASCADE"))
    # None: dismissed for good. A time: snoozed, and back after it.
    until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SavedView(Base):
    """Explore filters and sort a user saved under a name."""

    __tablename__ = "saved_views"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_saved_views_user_name"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    # The Explore query: parameter name to its values, as in the page address.
    query: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Reservation(Base):
    """An issue held for one user. At most one active hold per issue, for 48 hours.

    A user holds up to three daily picks at once, one per slot.
    """

    __tablename__ = "issue_reservations"
    __table_args__ = (
        Index(
            "uq_issue_reservations_active",
            "card_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("issue_cards.id", ondelete="CASCADE"))
    # active, swapped (the user asked for another), expired (time ran out or a new day).
    status: Mapped[str] = mapped_column(String(20), default=ACTIVE)
    # The user's local date the pick belongs to, YYYY-MM-DD.
    day: Mapped[str] = mapped_column(String(10))
    # Which of the day's picks this is (picks.SLOTS), or "work" for an issue held
    # because the user started working on it from somewhere else.
    slot: Mapped[str] = mapped_column(String(20), default="best", server_default="best")
    fit: Mapped[float] = mapped_column(Float)
    reserved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Set when the user clicked Start working. A started hold survives a new day.
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    card: Mapped[IssueCard] = relationship(lazy="joined")


class RecommendationEvent(Base):
    """Every recommendation shown and what the user did with it, for a learned ranking later."""

    __tablename__ = "recommendation_events"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    repo_full_name: Mapped[str] = mapped_column(String(200))
    number: Mapped[int] = mapped_column(Integer)
    surface: Mapped[str] = mapped_column(String(20))  # daily, explore, issue
    action: Mapped[str] = mapped_column(String(20))  # shown, swapped, opened, github, expired
    fit: Mapped[float | None] = mapped_column(Float)
    parts: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FeatureInterest(Base):
    """An "I want this" click on a coming-soon feature. One per user and feature."""

    __tablename__ = "feature_interest"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    feature: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Workspace(Base):
    """One user working on one issue: their fork, branch, Codespace and pull request."""

    __tablename__ = "workspaces"
    __table_args__ = (UniqueConstraint("user_id", "repo_full_name", "number"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    repo_full_name: Mapped[str] = mapped_column(String(200))
    number: Mapped[int] = mapped_column(Integer)
    issue_title: Mapped[str] = mapped_column(Text)
    issue_url: Mapped[str | None] = mapped_column(String(500))
    # True on the practice repo, where everyone opens their first pull request.
    practice: Mapped[bool] = mapped_column(Boolean, default=False)
    # "codespace" or "local" (clone and work on your own computer).
    mode: Mapped[str] = mapped_column(String(20))
    # queued, working, ready, failed, pr_open, closed
    status: Mapped[str] = mapped_column(String(20))
    # [{"key", "label", "state": pending|running|done|failed|skipped, "detail"}]
    steps: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    # Shown above everything else: why it failed, or why it fell back to local.
    note: Mapped[str | None] = mapped_column(Text)
    help_url: Mapped[str | None] = mapped_column(String(500))
    fork_full_name: Mapped[str | None] = mapped_column(String(200))
    base_branch: Mapped[str | None] = mapped_column(String(200))
    base_sha: Mapped[str | None] = mapped_column(String(64))
    branch: Mapped[str | None] = mapped_column(String(200))
    codespace_name: Mapped[str | None] = mapped_column(String(200))
    codespace_url: Mapped[str | None] = mapped_column(String(500))
    codespace_state: Mapped[str | None] = mapped_column(String(40))
    codespace_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    pr_number: Mapped[int | None] = mapped_column(Integer)
    pr_url: Mapped[str | None] = mapped_column(String(500))
    pr_state: Mapped[str | None] = mapped_column(String(20))
    pr_opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Codespace time: when the current run was first and last seen running.
    codespace_up_since: Mapped[datetime | None] = mapped_column(UTCDateTime)
    codespace_up_last: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Commits on the branch already counted on the activity calendar.
    counted_commits: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class TrackedPull(Base):
    """A pull request a user opened, with the status the engine worked out for it."""

    __tablename__ = "tracked_pulls"
    __table_args__ = (UniqueConstraint("user_id", "repo_full_name", "number"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    repo_full_name: Mapped[str] = mapped_column(String(200))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500))
    state: Mapped[str] = mapped_column(String(20))  # open, closed
    merged: Mapped[bool] = mapped_column(Boolean, default=False)
    draft: Mapped[bool] = mapped_column(Boolean, default=False)
    # The engine's PullRequestStatus values: changes_requested, ci_failing, merged, ...
    status: Mapped[str] = mapped_column(String(30))
    needs_you: Mapped[str] = mapped_column(Text)
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    # A polite note for a stale PR, for the user to copy. Never posted for them.
    nudge: Mapped[str | None] = mapped_column(Text)
    days_quiet: Mapped[int] = mapped_column(Integer, default=0)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # The last few things that happened, newest last.
    timeline: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Notification(Base):
    """Something the user should know about, shown in the app and maybe emailed."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # pr_merged, changes_requested, ci_failing, merge_conflict, approved, stale,
    # closed_unmerged, workspace_problem
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    # A page in the app, and the thing on GitHub it is about.
    link: Mapped[str | None] = mapped_column(String(500))
    external_url: Mapped[str | None] = mapped_column(String(500))
    # The same event never makes two notifications (webhooks can arrive twice).
    dedupe_key: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    emailed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class SetupSettings(Base):
    """The one-time setup (/setup): commit identity, computer and Start working defaults.

    No row means the user has not done it yet. Never holds a password or a token.
    """

    __tablename__ = "setup_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    commit_name: Mapped[str] = mapped_column(String(100))
    commit_email: Mapped[str] = mapped_column(String(254))
    # windows, macos or linux (firstpr_platform.setup.SYSTEMS).
    system: Mapped[str] = mapped_column(String(10))
    # https, ssh or gh.
    clone_method: Mapped[str] = mapped_column(String(10))
    projects_folder: Mapped[str] = mapped_column(String(300))
    editor: Mapped[str] = mapped_column(String(20))
    # ask, codespace or local.
    start_default: Mapped[str] = mapped_column(String(10), default="ask")
    branch_pattern: Mapped[str] = mapped_column(String(100), default="firstpr/{number}-{title}")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class EmailPrefs(Base):
    """Email settings. No row means the defaults: email on, digest on."""

    __tablename__ = "email_prefs"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # The master switch: off means no email of any kind.
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    digest: Mapped[bool] = mapped_column(Boolean, default=True)
    last_digest_day: Mapped[str | None] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class XpTransaction(Base):
    """One XP award. Written only by the worker, for accepted work.

    `source` names what earned it (for example "pr:owner/repo#12:merged") and is
    unique per user, so the same event can never pay twice.
    """

    __tablename__ = "xp_transactions"
    __table_args__ = (UniqueConstraint("user_id", "source"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    # pr_merged, pr_approved, practice_done
    reason: Mapped[str] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(300))
    note: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserBadge(Base):
    __tablename__ = "user_badges"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    badge: Mapped[str] = mapped_column(String(40), primary_key=True)
    earned_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DailyActivity(Base):
    """Active time on one day of the user's own calendar (their time zone)."""

    __tablename__ = "daily_activity"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    # Minutes on the site: tab visible and used in the last 2 minutes.
    web_minutes: Mapped[int] = mapped_column(Integer, default=0)
    # Minutes a Codespace was running, minus the idle time before it stopped.
    codespace_minutes: Mapped[int] = mapped_column(Integer, default=0)
    # Commits pushed to FirstPR branches that day.
    commits: Mapped[int] = mapped_column(Integer, default=0)


class TrendingRepo(Base):
    """A public GitHub repo FirstPR tracks for the global Trending ranking.

    Found by GitHub search once a day and refreshed every hour. Identified by
    GitHub's own id, so a renamed or transferred repo stays one row.
    """

    __tablename__ = "trending_repos"

    github_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    node_id: Mapped[str] = mapped_column(String(100))
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(100))
    stars: Mapped[int] = mapped_column(Integer, default=0)
    forks: Mapped[int] = mapped_column(Integer, default=0)
    open_issues: Mapped[int] = mapped_column(Integer, default=0)
    # Open issues labelled "good first issue"; None until the first refresh.
    good_first_issues: Mapped[int | None] = mapped_column(Integer)
    # Open issues labelled "help wanted"; None until the first refresh.
    help_wanted: Mapped[int | None] = mapped_column(Integer)
    # Commits on the default branch in the last 7 days.
    commits_week: Mapped[int | None] = mapped_column(Integer)
    html_url: Mapped[str | None] = mapped_column(String(500))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    fork: Mapped[bool] = mapped_column(Boolean, default=False)
    repo_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    pushed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Last time a search returned it. Repos no search finds for a month stop being refreshed.
    last_found_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    refreshed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class TrendingHourly(Base):
    """Stars once an hour, kept two days, for the "today" window."""

    __tablename__ = "trending_hourly"

    github_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    taken_at: Mapped[datetime] = mapped_column(UTCDateTime, primary_key=True)
    stars: Mapped[int] = mapped_column(Integer)
    forks: Mapped[int] = mapped_column(Integer, default=0)


class TrendingDaily(Base):
    """The first star count seen each UTC day, kept 35 days, for the week and month windows."""

    __tablename__ = "trending_daily"

    github_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    stars: Mapped[int] = mapped_column(Integer)
    forks: Mapped[int] = mapped_column(Integer, default=0)


class TrendingRank(Base):
    """One global ranking per window and language, rebuilt every hour, read by everyone."""

    __tablename__ = "trending_ranks"

    window: Mapped[str] = mapped_column(String(10), primary_key=True)  # day, week, month
    language: Mapped[str] = mapped_column(String(100), primary_key=True)  # "" = all
    rank: Mapped[int] = mapped_column(Integer, primary_key=True)
    github_id: Mapped[int] = mapped_column(BigInteger)
    stars_gained: Mapped[int] = mapped_column(Integer)
    forks_gained: Mapped[int] = mapped_column(Integer, default=0)
    # The trending score T, 0 to 1 (see firstpr_platform.trending).
    score: Mapped[float] = mapped_column(Float, default=0.0)
    # The score's parts, each 0 to 1, so the list can be re-ordered with anyone's weights.
    stars_part: Mapped[float] = mapped_column(Float, default=0.0)
    forks_part: Mapped[float] = mapped_column(Float, default=0.0)
    commits_part: Mapped[float] = mapped_column(Float, default=0.0)
    good_issues_part: Mapped[float] = mapped_column(Float, default=0.0)
    # "growth": counted from our own snapshots; "new": created inside the window,
    # so all its stars are new.
    method: Mapped[str] = mapped_column(String(10))
    # When the gain is measured from: the window start, or later while history builds up.
    since: Mapped[datetime] = mapped_column(UTCDateTime)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime)


# Full-text search (firstpr_platform.search). One expression per kind of result; the GIN
# indexes below are built on exactly these, so PostgreSQL can use them. "simple" keeps
# words as written (no English stemming), which suits repo names and handles.


def _words(column: Any) -> Any:
    """Punctuation in names becomes spaces, so "pallets/flask" is two words."""
    return func.translate(column, literal_column("'/-_.'"), literal_column("'    '"))


def _document(*parts: Any) -> Any:
    joined = parts[0]
    for part in parts[1:]:
        joined = joined.op("||")(literal_column("' '")).op("||")(part)
    return func.to_tsvector(literal_column("'simple'"), joined)


_cards = IssueCard.__table__.c
_users = User.__table__.c
ISSUE_DOCUMENT = _document(_cards.title, _words(_cards.repo_full_name))
REPO_DOCUMENT = _document(
    _words(_cards.repo_full_name),
    func.coalesce(_cards.repo_description, literal_column("''")),
)
PERSON_DOCUMENT = _document(_words(_users.handle), func.coalesce(_users.name, literal_column("''")))

# PostgreSQL only: SQLite has no full-text search, and search falls back to LIKE there.
# A function index cannot find its table by itself, so each is added to its table.
for _table, _name, _document_expr in (
    (cast(Table, IssueCard.__table__), "ix_issue_cards_search", ISSUE_DOCUMENT),
    (cast(Table, IssueCard.__table__), "ix_issue_cards_repo_search", REPO_DOCUMENT),
    (cast(Table, User.__table__), "ix_users_search", PERSON_DOCUMENT),
):
    _table.append_constraint(
        Index(_name, _document_expr, postgresql_using="gin").ddl_if(dialect="postgresql")
    )


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def open_session(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        yield session
