from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

import uvicorn
from alembic.config import Config

from alembic import command
from cairn.core.logging import configure_logging
from cairn.daemon.scheduler import DiscoveryScheduler
from cairn.discovery.schemas import SourceCreate
from cairn.runtime import create_runtime


def _print(value: Any) -> None:
    print(json.dumps(value, indent=2, default=str))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cairn", description="Cairn backend")
    commands = parser.add_subparsers(dest="command", required=True)

    db = commands.add_parser("db")
    db_commands = db.add_subparsers(dest="db_command", required=True)
    db_commands.add_parser("upgrade")
    backup = db_commands.add_parser("backup")
    backup.add_argument("--output", type=Path, required=True)
    verify = db_commands.add_parser("verify-backup")
    verify.add_argument("--input", type=Path, required=True)

    profile = commands.add_parser("profile")
    profile_commands = profile.add_subparsers(dest="profile_command", required=True)
    ingest = profile_commands.add_parser("ingest")
    ingest.add_argument("--candidate", required=True)
    ingest.add_argument("--resume", type=Path, required=True)
    show = profile_commands.add_parser("show")
    show.add_argument("--candidate", required=True)
    show.add_argument("--private", action="store_true")
    validate = profile_commands.add_parser("validate")
    validate.add_argument("--candidate", required=True)
    evidence = profile_commands.add_parser("evidence")
    evidence.add_argument("--candidate", required=True)
    evidence.add_argument("--skill", required=True)
    diff = profile_commands.add_parser("diff")
    diff.add_argument("--candidate", required=True)
    diff.add_argument("--from", dest="from_version", type=int, required=True)
    diff.add_argument("--to", dest="to_version", type=int, required=True)

    discovery = commands.add_parser("discovery")
    discovery_commands = discovery.add_subparsers(dest="discovery_command", required=True)
    add = discovery_commands.add_parser("source-add")
    add.add_argument("--name", required=True)
    add.add_argument("--type", choices=["greenhouse", "lever", "ashby"], required=True)
    add.add_argument("--board", required=True)
    add.add_argument("--company", required=True)
    add.add_argument("--region", choices=["global", "eu"], default="global")
    discovery_commands.add_parser("source-list")
    enable = discovery_commands.add_parser("source-enable")
    enable.add_argument("--source-id", required=True)
    disable = discovery_commands.add_parser("source-disable")
    disable.add_argument("--source-id", required=True)
    run = discovery_commands.add_parser("run")
    run.add_argument("--source-id", action="append")
    discovery_commands.add_parser("worker")

    daemon = commands.add_parser("daemon")
    daemon_commands = daemon.add_subparsers(dest="daemon_command", required=True)
    daemon_commands.add_parser("health")
    daemon_commands.add_parser("recover")

    notifications = commands.add_parser("notifications")
    notifications_commands = notifications.add_subparsers(
        dest="notifications_command", required=True
    )
    notifications_commands.add_parser("pending")
    notifications_commands.add_parser("deliver")

    application = commands.add_parser("application")
    application_commands = application.add_subparsers(dest="application_command", required=True)
    identify = application_commands.add_parser("identify")
    identify.add_argument("--candidate", required=True)
    identify.add_argument("--job-id", required=True)
    for name in (
        "approve-preparation",
        "mark-packet-ready",
        "start-review",
        "approve-submission",
        "prepare-handoff",
        "confirm-submitted",
        "show",
    ):
        sub = application_commands.add_parser(name)
        sub.add_argument("--application-id", required=True)
    start_prep = application_commands.add_parser("start-preparation")
    start_prep.add_argument("--application-id", required=True)
    start_prep.add_argument("--tailored-resume-id")
    start_prep.add_argument("--cover-letter")
    outcome = application_commands.add_parser("record-outcome")
    outcome.add_argument("--application-id", required=True)
    outcome.add_argument("--outcome", required=True)
    reject = application_commands.add_parser("reject")
    reject.add_argument("--application-id", required=True)
    reject.add_argument("--reason", default="")
    list_apps = application_commands.add_parser("list")
    list_apps.add_argument("--candidate", required=True)

    vault = commands.add_parser("vault")
    vault_commands = vault.add_subparsers(dest="vault_command", required=True)
    set_answer = vault_commands.add_parser("set-answer")
    set_answer.add_argument("--candidate", required=True)
    set_answer.add_argument("--question", required=True)
    set_answer.add_argument("--answer", required=True)
    set_answer.add_argument(
        "--classification",
        required=True,
        choices=["ordinary", "personal", "sensitive", "highly_sensitive"],
    )
    list_answers = vault_commands.add_parser("list-answers")
    list_answers.add_argument("--candidate", required=True)
    attach = vault_commands.add_parser("attach-answer")
    attach.add_argument("--application-id", required=True)
    attach.add_argument("--question", required=True)
    attach.add_argument("--answer", required=True)
    attach.add_argument("--classification")
    attach.add_argument("--no-reuse", action="store_true")
    review = vault_commands.add_parser("review-answer")
    review.add_argument("--answer-id", required=True)
    app_answers = vault_commands.add_parser("list-application-answers")
    app_answers.add_argument("--application-id", required=True)

    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    return parser


def _database_path(url: str) -> Path:
    if not url.startswith("sqlite:///"):
        raise ValueError("Backup commands currently support SQLite only")
    return Path(url.removeprefix("sqlite:///"))


def main() -> None:
    args = _parser().parse_args()
    runtime = create_runtime()
    configure_logging(runtime.settings.log_level)
    if args.command == "db":
        if args.db_command == "upgrade":
            command.upgrade(Config("alembic.ini"), "head")
            return
        source = _database_path(runtime.settings.database_url)
        if args.db_command == "backup":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(source) as source_db, sqlite3.connect(args.output) as target_db:
                source_db.backup(target_db)
            _print({"status": "created", "path": str(args.output)})
            return
        with sqlite3.connect(args.input) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        _print({"integrity": integrity, "foreign_key_violations": len(foreign_keys)})
        if integrity != "ok" or foreign_keys:
            raise SystemExit(1)
        return
    if args.command == "profile":
        if args.profile_command == "ingest":
            _print(
                runtime.profiles.ingest_resume(args.candidate, args.resume).model_dump(mode="json")
            )
        elif args.profile_command == "show":
            _print(runtime.profiles.get_profile(args.candidate, include_private=args.private))
        elif args.profile_command == "validate":
            _print(runtime.profiles.validate(args.candidate).model_dump(mode="json"))
        elif args.profile_command == "evidence":
            _print(runtime.profiles.evidence_for_skill(args.candidate, args.skill))
        else:
            _print(runtime.profiles.diff(args.candidate, args.from_version, args.to_version))
        return
    if args.command == "discovery":
        if args.discovery_command == "source-add":
            source_id = runtime.discovery.add_source(
                SourceCreate(
                    name=args.name,
                    connector_type=args.type,
                    board_identifier=args.board,
                    company_name=args.company,
                    config={"region": args.region} if args.type == "lever" else {},
                )
            )
            _print({"id": source_id})
        elif args.discovery_command == "source-list":
            _print(runtime.discovery.list_sources())
        elif args.discovery_command in {"source-enable", "source-disable"}:
            enabled = args.discovery_command == "source-enable"
            runtime.discovery.set_source_enabled(args.source_id, enabled)
            _print({"source_id": args.source_id, "enabled": enabled})
        elif args.discovery_command == "run":
            _print(asyncio.run(runtime.discovery.run(args.source_id)).model_dump(mode="json"))
        else:
            DiscoveryScheduler(
                runtime.discovery,
                runtime.settings.discovery_interval_minutes,
                runtime.settings.scheduler_timezone,
                notifications=runtime.notifications,
            ).start()
        return
    if args.command == "daemon":
        if args.daemon_command == "health":
            _print(runtime.discovery.health_report())
        else:
            _print(runtime.discovery.recover_interrupted_runs())
        return
    if args.command == "notifications":
        if args.notifications_command == "pending":
            _print([n.model_dump(mode="json") for n in runtime.notifications.list_pending()])
        else:
            _print(runtime.notifications.deliver_pending())
        return
    if args.command == "application":
        cmd = args.application_command
        if cmd == "identify":
            _print(
                runtime.applications.identify(args.candidate, args.job_id).model_dump(mode="json")
            )
        elif cmd == "list":
            _print(
                [
                    a.model_dump(mode="json")
                    for a in runtime.applications.list_for_candidate(args.candidate)
                ]
            )
        elif cmd == "approve-preparation":
            _print(
                runtime.applications.approve_preparation(args.application_id).model_dump(
                    mode="json"
                )
            )
        elif cmd == "start-preparation":
            _print(
                runtime.applications.start_preparation(
                    args.application_id, args.tailored_resume_id, args.cover_letter
                ).model_dump(mode="json")
            )
        elif cmd == "mark-packet-ready":
            _print(
                runtime.applications.mark_packet_ready(args.application_id).model_dump(mode="json")
            )
        elif cmd == "start-review":
            _print(runtime.applications.start_review(args.application_id).model_dump(mode="json"))
        elif cmd == "approve-submission":
            _print(
                runtime.applications.approve_submission(args.application_id).model_dump(mode="json")
            )
        elif cmd == "prepare-handoff":
            _print(
                runtime.applications.prepare_handoff(args.application_id).model_dump(mode="json")
            )
        elif cmd == "confirm-submitted":
            _print(
                runtime.applications.confirm_submitted(args.application_id).model_dump(mode="json")
            )
        elif cmd == "record-outcome":
            _print(
                runtime.applications.record_outcome(args.application_id, args.outcome).model_dump(
                    mode="json"
                )
            )
        elif cmd == "reject":
            _print(
                runtime.applications.reject(args.application_id, args.reason).model_dump(
                    mode="json"
                )
            )
        else:
            _print(runtime.applications.get(args.application_id).model_dump(mode="json"))
        return
    if args.command == "vault":
        cmd = args.vault_command
        if cmd == "set-answer":
            _print(
                runtime.applications.set_vault_answer(
                    args.candidate, args.question, args.answer, args.classification
                ).model_dump(mode="json")
            )
        elif cmd == "list-answers":
            _print(
                [
                    a.model_dump(mode="json")
                    for a in runtime.applications.list_vault_answers(args.candidate)
                ]
            )
        elif cmd == "attach-answer":
            _print(
                runtime.applications.attach_answer(
                    args.application_id,
                    args.question,
                    args.answer,
                    args.classification,
                    not args.no_reuse,
                ).model_dump(mode="json")
            )
        elif cmd == "review-answer":
            _print(runtime.applications.review_answer(args.answer_id).model_dump(mode="json"))
        else:
            _print(
                [
                    a.model_dump(mode="json")
                    for a in runtime.applications.list_answers(args.application_id)
                ]
            )
        return
    uvicorn.run("cairn.api:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
