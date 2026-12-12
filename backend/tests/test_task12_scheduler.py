"""Task card #12: second-level scheduled jobs."""

import asyncio
import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Message, ScheduledJob
from app.services import scheduler_service


def _channel(client, headers):
    slug = f"job-{uuid.uuid4().hex[:8]}"
    response = client.post("/api/channels", headers=headers, json={"slug": slug, "name": slug})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_scheduled_job_crud_and_run_now(client, admin_headers):
    channel = _channel(client, admin_headers)
    created = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "日报提醒", "prompt": "整理今日进度",
              "delay_seconds": 60},
    )
    assert created.status_code == 201, created.text
    job = created.json()["data"]
    assert job["schedule_type"] == "once"
    assert job["destination_type"] == "main"
    assert job["next_run_at"] is not None
    listed = client.get("/api/scheduled-jobs", params={"channel_id": channel["id"]},
                        headers=admin_headers)
    assert listed.json()["data"]["total"] == 1
    updated = client.patch(f"/api/scheduled-jobs/{job['id']}", headers=admin_headers,
                           json={"title": "日报提醒-改", "enabled": False})
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["title"] == "日报提醒-改"
    assert updated.json()["data"]["enabled"] is False
    ran = client.post(f"/api/scheduled-jobs/{job['id']}/run-now", headers=admin_headers)
    assert ran.status_code == 200, ran.text
    assert ran.json()["data"]["last_status"] == "ok"
    assert ran.json()["data"]["enabled"] is False
    deleted = client.delete(f"/api/scheduled-jobs/{job['id']}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get("/api/scheduled-jobs", params={"channel_id": channel["id"]},
                      headers=admin_headers).json()["data"]["total"] == 0


def test_due_reminder_is_executed_once(client, admin_headers):
    channel = _channel(client, admin_headers)
    created = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "立即提醒", "prompt": "喝水",
              "delay_seconds": 0},
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["data"]["id"]
    count = asyncio.run(scheduler_service.run_due_jobs_once())
    assert count >= 1
    with SessionLocal() as db:
        job = db.get(ScheduledJob, job_id)
        assert job.last_status == "ok"
        assert job.enabled is False
        message = db.scalar(select(Message).where(
            Message.channel_id == channel["id"], Message.content.contains("立即提醒")
        ))
        assert message is not None
        assert message.meta["scheduled_job_id"] == job_id


def test_schedule_validation_and_daily_job(client, admin_headers):
    channel = _channel(client, admin_headers)
    bad_interval = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "太快", "prompt": "x",
              "schedule_type": "interval", "interval_seconds": 9},
    )
    assert bad_interval.status_code == 422
    bad_daily = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "坏时间", "prompt": "x",
              "schedule_type": "daily", "daily_time": "25:00"},
    )
    assert bad_daily.status_code == 400
    good_daily = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "每日站会", "prompt": "汇报",
              "schedule_type": "daily", "daily_time": "08:30"},
    )
    assert good_daily.status_code == 201, good_daily.text
    assert good_daily.json()["data"]["next_run_at"] is not None


def test_once_job_requires_run_at_or_delay(client, admin_headers):
    channel = _channel(client, admin_headers)
    response = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "title": "无时间", "prompt": "x",
              "schedule_type": "once"},
    )
    assert response.status_code == 400


def test_target_agent_job_creates_routed_message(client, admin_headers, agent_factory):
    channel = _channel(client, admin_headers)
    agent = agent_factory()
    created = client.post(
        "/api/scheduled-jobs", headers=admin_headers,
        json={"channel_id": channel["id"], "target_agent_id": agent["id"],
              "title": "定向任务", "prompt": "检查构建", "delay_seconds": 30},
    )
    assert created.status_code == 201, created.text
    ran = client.post(f"/api/scheduled-jobs/{created.json()['data']['id']}/run-now",
                      headers=admin_headers)
    assert ran.status_code == 200, ran.text
    with SessionLocal() as db:
        message = db.scalar(select(Message).where(
            Message.channel_id == channel["id"], Message.content.contains("@")
        ))
        assert message is not None
        assert message.content.startswith(f"@{agent['handle']} ")
        assert message.mentions == [agent["handle"]]
