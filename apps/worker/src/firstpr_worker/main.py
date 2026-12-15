"""The worker. Run with `arq firstpr_worker.main.WorkerSettings`.

Every minute it writes a heartbeat the API's health check reads. Every 30
minutes it syncs the shared catalogue with the app's token, and 15 minutes
later it queues a personal sync for each active user with repos of their own.
After each sync it rebuilds the issue cards the API reads, and every 15
minutes it holds a daily pick for active users whose local day has none yet.
Workspaces are set up when a user clicks Start working, and every 5 minutes
their Codespaces and pull requests are checked (reads only). Every 2 hours it
works out the status of everyone's pull requests, notifying them of changes,
and every hour it sends the 8 o'clock digest to whoever is at 8 o'clock.
Every 10 minutes it saves the site minutes counted in Redis to the activity
calendar; the 5-minute workspace check adds Codespace time and pushed commits.
Webhooks from GitHub are handled as they arrive.
"""

from __future__ import annotations

import os
import time
from typing import Any, ClassVar

import sentry_sdk
from arq import cron, func
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import create_async_engine

from firstpr_platform.analytics import Analytics
from firstpr_platform.crypto import TokenBox
from firstpr_platform.db import session_factory
from firstpr_platform.github_app import AppTokenSource
from firstpr_platform.github_oauth import GitHubOAuth
from firstpr_platform.notify import Mailer, signing_key
from firstpr_worker.catalogue import Catalogue, ensure_database
from firstpr_worker.jobs import (
    cards_if_empty,
    check_opt_outs,
    check_workspaces,
    flush_activity,
    forget_user,
    handle_webhook,
    make_daily_picks,
    poll_workspace,
    refresh_cards,
    refresh_trending,
    seed_catalogue,
    send_digests,
    start_workspace,
    sync_active_users,
    sync_catalogue,
    sync_if_stale,
    sync_user,
    track_active_users,
    track_pull,
    track_user,
    trending_if_empty,
)
from firstpr_worker.settings import Settings

# Must match HEARTBEAT_KEY in apps/api.
HEARTBEAT_KEY = "firstpr:worker:heartbeat"
HEARTBEAT_TTL_SECONDS = 3600


async def heartbeat(ctx: dict[str, Any]) -> float:
    now = time.time()
    await ctx["redis"].set(HEARTBEAT_KEY, str(now), ex=HEARTBEAT_TTL_SECONDS)
    return now


async def startup(ctx: dict[str, Any]) -> None:
    settings = Settings()
    if settings.sentry_dsn:
        # Errors in jobs go to Sentry. No personal data: ids only, never tokens.
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            send_default_pii=False,
            traces_sample_rate=0.0,
        )
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    ctx["settings"] = settings
    ctx["engine"] = engine
    ctx["db"] = session_factory(engine)
    ensure_database(settings.catalogue_database_url)
    ctx["catalogue"] = Catalogue(
        settings.catalogue_database_url,
        settings.budget_pause_share,
        api_url=settings.github_api_url,
    )
    ctx["app_tokens"] = None
    if settings.app_configured:
        ctx["app_tokens"] = AppTokenSource(
            settings.github_app_id,
            # .env files carry the key on one line with \n for each line break.
            settings.github_app_private_key.get_secret_value().replace("\\n", "\n"),
            settings.github_installation_id,
        )
    ctx["box"] = ctx["oauth"] = None
    if settings.users_configured:
        ctx["box"] = TokenBox(settings.token_keys.get_secret_value())
        ctx["oauth"] = GitHubOAuth(
            settings.github_client_id,
            settings.github_client_secret.get_secret_value(),
            redirect_uri="",  # only used for refreshing tokens here
        )
    ctx["mailer"] = Mailer(
        settings.resend_api_key.get_secret_value(),
        settings.email_from,
        settings.public_url,
        signing_key(settings.token_keys.get_secret_value()),
        api_url=settings.resend_url,
    )
    ctx["analytics"] = Analytics(settings.posthog_key, settings.posthog_host)
    await heartbeat(ctx)
    await seed_catalogue(ctx)
    await cards_if_empty(ctx)
    await trending_if_empty(ctx)
    await sync_if_stale(ctx)


async def shutdown(ctx: dict[str, Any]) -> None:
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()


def _track_schedule() -> dict[str, Any]:
    """When to check everyone's pull requests: every 2 hours unless set otherwise.

    FIRSTPR_TRACK_EVERY_MINUTES makes it more often, for example where GitHub's
    webhooks cannot reach the server (a laptop on localhost) and polling is all
    there is. Values under an hour must divide 60; longer ones are whole hours.
    """
    every = int(os.environ.get("FIRSTPR_TRACK_EVERY_MINUTES", "120"))
    if every < 60:
        step = every if every > 0 and 60 % every == 0 else 30
        return {"minute": set(range(40 % step, 60, step))}
    return {"hour": set(range(0, 24, max(1, every // 60))), "minute": 40}


# keep_result=0 frees a job's id as soon as it finishes, so the API and webhooks
# can queue the same sync again ("sync this soon") without waiting a day.
_SYNC = {"keep_result": 0, "max_tries": 3, "timeout": 30 * 60}


class WorkerSettings:
    functions: ClassVar = [
        heartbeat,
        func(sync_catalogue, **_SYNC),  # type: ignore[arg-type]
        func(sync_user, **_SYNC),  # type: ignore[arg-type]
        func(sync_active_users, keep_result=0),
        func(handle_webhook, keep_result=0, max_tries=5),
        func(refresh_cards, keep_result=0, timeout=30 * 60),
        func(make_daily_picks, keep_result=0),
        func(start_workspace, keep_result=0, max_tries=1, timeout=10 * 60),
        func(poll_workspace, keep_result=0, max_tries=1),
        func(check_workspaces, keep_result=0, timeout=10 * 60),
        func(track_user, keep_result=0, timeout=10 * 60),
        func(track_pull, keep_result=0),
        func(track_active_users, keep_result=0),
        func(send_digests, keep_result=0, timeout=10 * 60),
        func(flush_activity, keep_result=0),
        func(check_opt_outs, keep_result=0, timeout=30 * 60),
        func(forget_user, keep_result=0),
        func(refresh_trending, keep_result=0, max_tries=1, timeout=50 * 60),
    ]
    # Scheduled runs do not take the timeout given to func() above; without their
    # own they are stopped after arq's default of 5 minutes.
    cron_jobs: ClassVar = [
        cron(heartbeat, second=0, run_at_startup=False),
        cron(
            sync_catalogue, minute={0, 30}, second=10, timeout=30 * 60, unique=True, keep_result=0
        ),
        cron(sync_active_users, minute={15, 45}, second=10, unique=True, keep_result=0),
        cron(make_daily_picks, minute={5, 20, 35, 50}, second=10, unique=True, keep_result=0),
        cron(
            check_workspaces,
            minute=set(range(2, 60, 5)),
            second=0,
            timeout=10 * 60,
            unique=True,
            keep_result=0,
        ),
        cron(track_active_users, **_track_schedule(), second=0, unique=True, keep_result=0),
        cron(send_digests, minute=25, second=0, timeout=10 * 60, unique=True, keep_result=0),
        cron(flush_activity, minute=set(range(1, 60, 10)), second=30, unique=True, keep_result=0),
        # Hourly, but each repo is read at most once a day.
        # Hourly; searches GitHub only once a day.
        cron(refresh_trending, minute=35, second=0, timeout=50 * 60, unique=True, keep_result=0),
        cron(check_opt_outs, minute=50, second=0, timeout=30 * 60, unique=True, keep_result=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(
        os.environ.get("FIRSTPR_REDIS_URL", "redis://localhost:6379/0")
    )
