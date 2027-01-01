"""P4 tests: multi-domain planner, built-in AST-safe skills, honest connectors, and packaging."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from unittest.mock import patch

from core.composio_bridge import ComposioBridge
from core.connectors.meta_ads_connector import MetaAdsConnector
from core.connectors.metatrader_engine import MetaTraderEngine
from core.connectors.stripe_connector import StripeConnector
from core.intelligence_planner import AutonomousPlanner
from core.live.tool_dispatcher import ToolRouter
from core.skill_forge import SkillForge

ROOT = Path(__file__).resolve().parents[1]


def test_builtin_skills_load_and_pass_ast_validation():
    forge = SkillForge(skills_dir=ROOT / "skills")
    loaded = forge.load_all_skills()
    expected = {
        "skill_system_automation_playbook",
        "skill_cyber_defense_checklist",
        "skill_video_production_director",
        "skill_digital_marketing_strategist",
        "skill_business_growth_analyst",
        "skill_self_thinking_decomposer",
    }
    assert expected.issubset(set(loaded))


def test_all_builtin_skills_return_real_deterministic_outputs():
    forge = SkillForge(skills_dir=ROOT / "skills")
    forge.load_all_skills()

    auto = forge.run_skill("system_automation_playbook", {"task": "daily backup", "target_os": "linux"})
    assert auto["ok"] is True
    assert "systemd" in auto["scheduler_hint"]

    cyber_blocked = forge.run_skill("cyber_defense_checklist", {"authorized_scope": False})
    assert cyber_blocked["ok"] is False

    cyber = forge.run_skill(
        "cyber_defense_checklist",
        {
            "headers": {"X-Content-Type-Options": "nosniff", "Access-Control-Allow-Origin": "*"},
            "open_ports": [23, 6379],
            "sample_secret": "a9F!k2P#x8M$q5R@z1L&",
            "authorized_scope": True,
        },
    )
    assert cyber["ok"] is True
    assert cyber["scope"] == "defensive_authorized"
    assert cyber["posture_score"] < 100
    assert cyber["entropy"]["likely_secret_or_strong_token"] is True

    video = forge.run_skill("video_production_director", {"topic": "Launch Reel", "duration_seconds": 60, "aspect_ratio": "9:16"})
    assert video["ok"] is True
    assert video["resolution"] == "1080x1920"
    assert video["loudness_target_lufs"] == -14.0
    assert len(video["scenes"]) == 4

    mkt = forge.run_skill(
        "digital_marketing_strategist",
        {"ad_spend": 1000, "impressions": 50000, "clicks": 1000, "conversions": 50, "revenue": 4000, "gross_margin_pct": 80, "monthly_churn_pct": 5},
    )
    assert mkt["ok"] is True
    assert mkt["metrics"]["ctr_pct"] == 2.0
    assert mkt["metrics"]["roas"] == 4.0
    assert mkt["metrics"]["breakeven_roas"] == 1.25
    assert mkt["metrics"]["cpa"] == 20.0

    biz = forge.run_skill(
        "business_growth_analyst",
        {"mrr": 10000, "monthly_burn": 12000, "cash_on_hand": 45000, "gross_margin_pct": 75, "monthly_growth_pct": 10, "churn_pct": 3},
    )
    assert biz["ok"] is True
    assert biz["metrics"]["arr"] == 120000.0
    assert biz["metrics"]["net_burn_monthly"] == 4500.0
    assert biz["metrics"]["runway_months"] == 10.0

    dag = forge.run_skill("self_thinking_decomposer", {"objective": "Launch"})
    assert dag["ok"] is True
    assert len(dag["milestones"]) == 5
    assert len(dag["clarifying_questions"]) >= 1


def test_autonomous_planner_domains_gates_and_critic():
    planner = AutonomousPlanner()
    assert len(planner.domain_cards()) == 6

    cyber_plan = planner.plan_mission("Run a defensive security audit and scan ports on my staging host")
    assert cyber_plan["ok"] is True
    assert "cybersecurity_defense" in cyber_plan["domains"]
    assert cyber_plan["requires_approval"] is True
    assert any("authorization" in g.lower() for g in cyber_plan["approval_gates"])
    assert cyber_plan["clarifying_question"] is not None

    video_plan = planner.plan_mission("Edit a 60 second YouTube video storyboard with captions and ffmpeg pipeline")
    assert "video_media_studio" in video_plan["domains"]
    assert "skill_video_production_director" in video_plan["recommended_skills"]

    mkt_plan = planner.plan_mission("Create a digital marketing funnel and send email campaign")
    assert "digital_marketing" in mkt_plan["domains"]
    assert mkt_plan["requires_approval"] is True

    empty = planner.plan_mission("   ")
    assert empty["ok"] is False


def test_tool_router_routes_intelligence_group():
    router = ToolRouter(max_tools=80)
    inferred = router.infer_groups("Build a digital marketing campaign ROAS plan")
    assert "intelligence" in inferred
    assert "workspace" in inferred
    def get_current_time():
        return "now"

    def enable_tool_group(g):
        return g

    def plan_autonomous_mission(goal):
        return goal

    def run_builtin_skill(name, params_json="{}"):
        return name

    available = {
        "get_current_time": get_current_time,
        "enable_tool_group": enable_tool_group,
        "plan_autonomous_mission": plan_autonomous_mission,
        "run_builtin_skill": run_builtin_skill,
    }
    selected = router.select_tools(available, context_text="Build a digital marketing campaign ROAS plan")
    names = {fn.__name__ for fn in selected}
    assert "plan_autonomous_mission" in names
    assert "run_builtin_skill" in names


def test_unconfigured_connectors_never_fake_live_data():
    env_clean = {k: "" for k in ("STRIPE_API_KEY", "STRIPE_SECRET_KEY", "META_ACCESS_TOKEN", "META_ADS_ACCESS_TOKEN", "COMPOSIO_API_KEY", "VICTOR_ALLOW_DEMO_DATA")}
    with patch.dict(os.environ, env_clean, clear=False):
        stripe = StripeConnector(api_key="")
        assert stripe.list_invoices() == []
        assert stripe.get_balance()["status"] == "unconfigured"
        reminder = stripe.send_invoice_reminder("inv_1", "a@example.com", "Hi", "Body")
        assert reminder["sent"] is False
        assert reminder["status"] == "draft_staged"

        meta = MetaAdsConnector(access_token="", account_id="")
        assert meta.get_ad_sets() == []
        assert meta.pause_ad_set("ad_1")["status"] == "unconfigured"
        assert meta.update_ad_set_budget("ad_1", 5000)["status"] == "unconfigured"

        bridge = ComposioBridge(api_key="")
        for app in ("quickbooks", "gmail", "notion", "slack", "hubspot"):
            res = bridge.execute_action(app, "list")
            assert res["status"] == "unconfigured"

        mt = MetaTraderEngine()
        assert mt.connected is False
        analysis = json.loads(mt.analyze_market("EURUSD"))
        assert analysis["status"] == "unavailable"
        trade = json.loads(mt.execute_trade("EURUSD", "BUY"))
        assert trade["status"] == "unavailable"


def test_packaging_and_web_hygiene():
    web_pkg = json.loads((ROOT / "interface" / "web" / "package.json").read_text(encoding="utf-8"))
    assert "@esbuild/linux-x64" not in web_pkg.get("dependencies", {})
    assert "aurora_orb.js" in web_pkg["scripts"]["check"]

    build_mjs = (ROOT / "interface" / "web" / "build.mjs").read_text(encoding="utf-8")
    assert "victor_shell.css" in build_mjs
    assert "aurora_orb.js" in build_mjs

    gradle = (ROOT / "packaging" / "android" / "VictorCompanion" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    manifest = (ROOT / "packaging" / "android" / "VictorCompanion" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'namespace = "com.victor.assistant"' in gradle
    assert 'applicationId = "com.victor.assistant"' in gradle
    assert 'package="com.victor.assistant"' in manifest
    assert 'versionCode = 14' in gradle and 'android:versionCode="14"' in manifest
    assert 'versionName = "5.4.2"' in gradle and 'android:versionName="5.4.2"' in manifest

    apk_sh = (ROOT / "packaging" / "android" / "build_apk.sh").read_text(encoding="utf-8")
    assert "victorandroid" not in apk_sh
    assert "VICTOR_KEYSTORE_PASSWORD" in apk_sh

    mac_sh = (ROOT / "packaging" / "macos" / "build_macos.sh").read_text(encoding="utf-8")
    assert "VICTOR.app" in mac_sh and "Info.plist" in mac_sh

    ci_yml = (ROOT / ".github" / "workflows" / "release-multiplatform.yml").read_text(encoding="utf-8")
    assert "build-macos:" in ci_yml
    assert "test_p4_intelligence_and_packaging.py" in ci_yml
    assert "build_deb.sh" in ci_yml
    assert re.search(r"VICTOR_KEYSTORE_PASSWORD", ci_yml)
