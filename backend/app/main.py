from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import static_pages
from app.routes import router
from app.config import settings
from app.blockchain.routes import router as blockchain_router
from app.blockchain.bitcoin_routes import router as bitcoin_router
from app.blockchain.investigation_routes import router as investigation_router
from app.blockchain.ethereum_routes import router as ethereum_router
from app.blockchain.evm_routes import router as evm_router
from app.blockchain.tron_routes import router as tron_router
from app.blockchain.solana_routes import router as solana_router
from app.blockchain.metering import meter_blockchain_search
from app.chains.routes import router as chains_router
from app.intel.routes import router as intel_router
from app.intel.source_history import record_at_start as record_source_versions, router as source_history_router
from app.intel.label_impact import router as label_impact_router
from app.intel.labels import router as labels_router
from app.intel.asset_registry import router as asset_registry_router
from app.intel.label_divergence import router as label_divergence_router
from app.intel.workspace import router as workspace_router
from app.intel.history_export import router as history_router
from app.intel.playbooks import router as playbooks_router
from app.intel.monitoring import router as monitoring_router
from app.intel.alert_triage import router as alert_triage_router, public_router as victim_guidance_router
from app.intel.alert_outcomes import router as alert_outcomes_router, admin_router as alert_outcomes_admin_router
from app.intel.alert_escalation import router as alert_escalation_router
from app.intel.alert_mutes import router as alert_mutes_router
from app.intel.custom_rules import router as custom_rules_router
from app.intel.alert_cases import router as alert_cases_router
from app.intel.shared_watches import router as shared_watches_router
from app.intel.monitoring_groups import router as monitoring_groups_router
from app.intel.alert_campaigns import router as alert_campaigns_router
from app.intel.alert_channels import router as alert_channels_router
from app.intel.analytics import router as analytics_router
from app.intel.org_lists import router as org_lists_router
from app.intel.risk_rules import router as risk_rules_router
from app.intel.cert_links import router as cert_links_router
from app.intel.osint import router as osint_router
from app.intel.domain_watch import router as domain_watch_router
from app.intel.stablecoin_health import router as stablecoins_router
from app.intel.usd_value import router as usd_router
from app.intel.onchain_price import router as onchain_price_router
from app.intel.llm import router as llm_router
from app.intel.ai_feedback import router as ai_feedback_router, admin_router as ai_feedback_admin_router
from app.activity_statement import router as activity_statement_router
from app.intel.designation_notices import router as designation_notices_router, admin_router as designation_admin_router
from app.intel.alert_latency import router as alert_latency_router
from app.intel.provider_agreement import router as provider_agreement_router
from app.intel.history_completeness import router as completeness_router
from app.intel.chain_check import router as chain_check_router
from app.intel.history_sync import router as history_sync_router
from app.intel.watch_targets import router as watch_targets_router
from app.intel.smart_account import router as smart_account_router
from app.intel.portfolio import router as portfolio_router
from app.intel.breach_report import router as breach_report_router
from app.intel.governance import router as governance_router
from app.intel.treasury import router as treasury_router
from app.intel.execution_evidence import router as execution_evidence_router
from app.intel.contract_versions import router as contract_versions_router
from app.intel.historical_balance import router as historical_balance_router
from app.intel.lending import router as lending_router
from app.intel.one_click import router as one_click_router
from app.intel.real_world_assets import router as real_world_assets_router
from app.intel.reconstruction import router as reconstruction_router
from app.intel.token_identity import router as token_identity_router
from app.intel.incident_timeline import router as incident_timeline_router
from app.intel.bridge_exposure import router as bridge_exposure_router
from app.intel.order_fills import router as order_fills_router
from app.intel.lending_market import router as lending_market_router
from app.intel.p2p_indicators import router as p2p_indicators_router
from app.intel.wallet_compare import router as wallet_compare_router
from app.intel.cluster_corrections import router as cluster_corrections_router
from app.intel.oracle_check import router as oracle_check_router
from app.intel.liquidity import router as liquidity_router
from app.intel.round_trades import router as round_trades_router
from app.intel.dependencies import router as dependencies_router
from app.intel.bridge_reserves import router as bridge_reserves_router
from app.intel.invariants import router as invariants_router
from app.intel.protocol_profile import router as protocol_profile_router
from app.intel.staking import router as staking_router
from app.intel.vesting import router as vesting_router
from app.intel.customers import router as customers_router
from app.intel.scam_network import router as scam_router
from app.intel.approvals import router as approvals_router
from app.intel.safe_monitor import router as safe_router
from app.intel.signing_preview import router as signing_preview_router
from app.intel.screening import router as screening_router
from app.intel.evm_execution import router as execution_router
from app.intel.defi import router as defi_router
from app.intel.protocol_registry import router as protocol_registry_router
from app.intel.balance_changes import router as balance_changes_router
from app.intel.mev_proxy import router as mev_proxy_router
from app.intel.canvas_export import router as canvas_router
from app.intel.utilities import router as utilities_router
from app.sharing import public_router as share_public_router, router as share_router
from app.team_workload import router as team_workload_router
from app.control_centre import router as control_router
from app.backup_ops import router as backup_router
from app.case_report import router as case_report_router
from app.case_bundle import router as case_bundle_router
from app.case_campaign import router as case_campaign_router
from app.library_advisories import router as library_advisories_router
from app.page_records import router as page_records_router
from app.case_custody import router as case_custody_router
from app.case_summary import router as case_summary_router
from app.case_client_explanation import router as case_client_explanation_router
from app.release_gate import router as release_gate_router
from app.case_company import router as case_company_router
from app.case_notices import router as case_notices_router
from app.intel.knowledge_graph import router as knowledge_graph_router
from app.playbook_runner import router as playbook_runner_router
from app.command_centre import router as command_centre_router
from app.evidence_retention import router as evidence_retention_router
from app.intel.directory import router as directory_router
from app.seats import router as seats_router
from app.subject_context import router as subject_context_router
from app.case_quota import router as case_quota_router
from app.case_throughput import router as case_throughput_router
from app.team_playbooks import router as team_playbooks_router, case_router as case_playbooks_router
from app.message_evidence import router as message_evidence_router
from app.media_evidence import router as media_evidence_router
from app.picture_text import router as picture_text_router
from app.case_intake import router as case_intake_router
from app.case_assistant import router as case_assistant_router
from app.provider_config import router as provider_router
from app.public_site import admin_router as scam_admin_router, public_router as site_public_router
from app.public_corrections import admin_router as correction_admin_router, public_router as correction_public_router
from app.platform_status import admin_router as status_admin_router, public_router as status_public_router
from app.case_members import router as case_members_router
from app.capacity_limits import router as capacity_limits_router
from app.submission_links import router as submission_links_router, public_router as submission_public_router
from app.api_sandbox import router as api_sandbox_router
from app.case_clients import router as case_clients_router, client_router as client_cases_router
from app.intel.uk_sanctions import router as uk_sanctions_router
from app.intel.bitcoinheist import router as bitcoinheist_router
from app.intel.graphsense import router as graphsense_router
from app.intel.ransomwhere import router as ransomwhere_router
from app.intel.entity_profile import router as entity_profile_router
from app.case_hypotheses import router as case_hypotheses_router
from app.workspace_search import router as workspace_search_router
from app.case_tasks import router as case_tasks_router, deadlines_router as case_deadlines_router
from app.case_time import router as case_time_router
from app.case_losses import router as case_losses_router
from app.case_recoveries import router as case_recoveries_router
from app.case_exhibits import router as case_exhibits_router
from app.case_report_revisions import router as case_report_revisions_router
from app.case_preservation import router as case_preservation_router
from app.case_preservation_queue import router as preservation_queue_router
from app.case_referral_docs import router as case_referral_docs_router
from app.case_authority import router as case_authority_router
from app.case_counsel import router as case_counsel_router
from app.case_loss_verification import router as case_loss_verification_router
from app.case_scope import router as case_scope_router
from app.case_client_intake import router as case_client_intake_router
from app.case_triage import router as case_triage_router
from app.case_receipts import router as case_receipts_router
from app.redaction import router as redaction_router
from app.report_quality import router as report_quality_router
from app.investigator_home import router as investigator_home_router
from app.evidence_manifest import router as evidence_manifest_router
from app.interop_export import router as interop_export_router
from app.intel.graph_analytics import router as graph_analytics_router
from app.evidence_graph import router as evidence_graph_router
from app.case_exports import router as case_exports_router
from app.intel.sanctions_asof import router as sanctions_asof_router
from app.public_quality import router as public_quality_router
from app.membership import public_router as plans_router, router as onboarding_router
from app.narrative_draft import router as narrative_draft_router
from app.multi_review import router as multi_review_router
from app.incident_response import router as incident_router
from app.entity_links import router as entity_links_router
from app.licence_register import router as licence_register_router
from app.knowledge_base import router as knowledge_router
from app.intel.fusion import router as fusion_router
from app.intel.risk_tiers import router as risk_tiers_router
from app.policy_templates import router as policy_router
from app.intel.threat_sharing import router as sharing_router
from app.intel.attribution_packs import router as packs_router
from app.case_pursuit import router as pursuit_router
from app.intel.rule_draft import router as rule_draft_router
from app.public_scam_lists import router as public_scam_lists_router
from app.support_desk import router as support_router, admin_router as support_admin_router
from app.intel.trace_cost import router as trace_cost_router
from app.intel.trace_templates import router as trace_templates_router
from app.intel.risk_models import router as risk_models_router
from app.intel.score_drift import router as score_drift_router
from app.intel.risk_reviews import router as risk_reviews_router
from app.intel.risk_simulation import router as risk_simulation_router
from app.intel.risk_profiles import router as risk_profiles_router
from app.intel.entity_groups import router as entity_groups_router
from app.intel.mbal import router as mbal_router
from app.db_intelligence import router as db_intel_router
from app.central_intel_routes import admin as central_admin_router, shared as central_shared_router
from app.copilot_plan import router as copilot_router, compare_router as compare_wallets_router
from app.report_compare import router as report_compare_router
from app.intel.issued_reports import public_router as issued_reports_router
from app.report_signing import admin_router as report_signing_admin_router, public_router as report_signing_router
from app.platform_settings import router as settings_router
from app.case_alert_rules import router as case_alert_rules_router
from app.case_management import router as case_router, initialize_case_store
from app.auth import router as auth_router, initialize_auth_store
from app.api_tokens import router as api_tokens_router
from app.account_export import router as account_export_router
from app.passkeys import router as passkeys_router
from app.audit import initialize_audit_store
from app.audit_routes import router as audit_router
from app.client_export_audit import router as client_export_audit_router
from app.development_progress import router as development_progress_router
from app.release_register import router as release_register_router
from app.entitlements import router as entitlements_router, admin_router as entitlements_admin_router, initialize_entitlements
from app.evidence_vault import router as evidence_router, initialize_vault_store
from app.hardening import (CSRFMiddleware, RateLimitMiddleware, RequestContextMiddleware,
                           SecurityHeadersMiddleware, allowed_hosts, api_docs_enabled,
                           api_rate_limit, audit_investigation_access, configure_logging,
                           enforce_runtime_config, readiness)

configure_logging()
_docs = api_docs_enabled()


def startup_stores():
    enforce_runtime_config()
    initialize_auth_store()
    from app.signup import ensure_schema as _signup_schema
    from app.db import connect as _connect
    with _connect() as _db:
        _signup_schema(_db)
    initialize_case_store()
    from app.case_report import ensure_schema as case_extras_schema
    from app.db import connect as _connect
    with _connect() as _db:
        case_extras_schema(_db)
    from app.provider_config import apply_settings
    apply_settings()
    initialize_audit_store()
    initialize_vault_store()
    initialize_entitlements()
    from app.db import connect
    from app.intel.labels import load_official_packs
    from app.intel.graphsense import correct_stored_categories
    with connect() as db:
        load_official_packs(db)
        correct_stored_categories(db)
    from app.intel import alert_channels, monitoring
    with connect() as db:   # new columns are added here, before two requests could add them at the same moment
        monitoring.ensure_schema(db)
        alert_channels.ensure_schema(db)
    record_source_versions()


@asynccontextmanager
async def lifespan(_app):
    startup_stores()
    import asyncio
    from app.intel import monitoring
    from app.chains import health
    task = asyncio.create_task(monitoring.background_loop()) if monitoring.interval_minutes() > 0 else None
    pending_task = (asyncio.create_task(monitoring.pending_loop()) if monitoring.interval_minutes() > 0
                    and monitoring.pending_interval_seconds() > 0 and not os.getenv("PYTEST_CURRENT_TEST") else None)
    event_task = asyncio.create_task(monitoring.event_subscription_loops()) if monitoring.any_subscription_enabled() else None
    health_task = asyncio.create_task(health.background_loop()) if health.interval_hours() > 0 else None
    from app.intel import sanctions as _sanctions
    sanctions_task = asyncio.create_task(_sanctions.background_loop()) if _sanctions.refresh_hours() > 0 and not os.getenv("PYTEST_CURRENT_TEST") else None
    from app import backup_ops
    backup_task = asyncio.create_task(backup_ops.background_loop()) if backup_ops.interval_hours() > 0 and not os.getenv("PYTEST_CURRENT_TEST") else None
    from app.intel import domain_watch
    domain_task = asyncio.create_task(domain_watch.background_loop()) if not os.getenv("PYTEST_CURRENT_TEST") else None
    if not os.getenv("PYTEST_CURRENT_TEST"):
        from app.intel.mbal import resume_on_startup
        resume_on_startup()
        from app import address_index, central_intel
        address_index.start(central_intel.index_ready)
    yield
    for t in (task, pending_task, event_task, health_task, sanctions_task, backup_task, domain_task):
        if t:
            t.cancel()


app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Independent Blockchain Investigation Platform",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

# Middleware order: the last added runs first. Request context wraps everything
# so audit events and logs carry the request ID.
from app.admission import AdmissionMiddleware  # noqa: E402
app.add_middleware(AdmissionMiddleware)  # innermost: after CSRF, rate limits and host checks (S11.7.02)
app.add_middleware(CSRFMiddleware)
app.add_middleware(RateLimitMiddleware, limit_per_minute=api_rate_limit())
app.add_middleware(SecurityHeadersMiddleware)
if allowed_hosts():
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts())
app.add_middleware(RequestContextMiddleware)
# Compress text responses (the 3D home-page bundle is ~600 kB raw, ~150 kB gzipped).
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
app.add_middleware(GZipMiddleware, minimum_size=1024)

from app.features import module_guard, router as features_router  # noqa: E402
investigation_guard = [Depends(audit_investigation_access)]
blockchain_investigation_guard = [Depends(audit_investigation_access), Depends(meter_blockchain_search)]
app.include_router(router)
app.include_router(blockchain_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(bitcoin_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(ethereum_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(evm_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(tron_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(solana_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(investigation_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(chains_router, prefix=settings.API_PREFIX, dependencies=blockchain_investigation_guard)
app.include_router(intel_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(source_history_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(provider_agreement_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(completeness_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(history_sync_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(chain_check_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(labels_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(label_impact_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(asset_registry_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(label_divergence_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(workspace_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(history_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(playbooks_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("playbooks")])
app.include_router(monitoring_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_triage_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(victim_guidance_router)
app.include_router(alert_outcomes_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_outcomes_admin_router)
app.include_router(designation_notices_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(stablecoins_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(watch_targets_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(smart_account_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(portfolio_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(monitoring_groups_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_campaigns_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_mutes_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_escalation_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(custom_rules_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_cases_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(shared_watches_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(alert_channels_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("alert_channels")])
app.include_router(analytics_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("analytics")])
app.include_router(org_lists_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(risk_rules_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("risk_rules")])
app.include_router(osint_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("osint")])
app.include_router(cert_links_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("osint")])
app.include_router(entity_profile_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("osint")])
app.include_router(domain_watch_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("osint")])
app.include_router(usd_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(onchain_price_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(llm_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("case_ai")])
app.include_router(ai_feedback_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("case_ai")])
app.include_router(ai_feedback_admin_router)
app.include_router(alert_latency_router)
app.include_router(customers_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("customers")])
app.include_router(scam_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("scam_network")])
app.include_router(approvals_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(safe_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("safe_monitor")])
app.include_router(signing_preview_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("safe_monitor")])
app.include_router(screening_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(breach_report_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(execution_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(defi_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("defi")])
app.include_router(governance_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("defi")])
app.include_router(treasury_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("defi")])
app.include_router(cluster_corrections_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
for bounded_router in (one_click_router, wallet_compare_router, historical_balance_router, execution_evidence_router, contract_versions_router, reconstruction_router, token_identity_router, p2p_indicators_router, incident_timeline_router, bridge_exposure_router, order_fills_router):
    app.include_router(bounded_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
for protocol_router in (oracle_check_router, liquidity_router, round_trades_router, dependencies_router, bridge_reserves_router, invariants_router, protocol_profile_router,
                        staking_router, vesting_router, lending_router, lending_market_router, real_world_assets_router):
    app.include_router(protocol_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("defi")])
app.include_router(protocol_registry_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("defi")])
app.include_router(balance_changes_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(mev_proxy_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(canvas_router, prefix=settings.API_PREFIX, dependencies=[*investigation_guard, module_guard("canvas_export")])
app.include_router(utilities_router, prefix=settings.API_PREFIX, dependencies=investigation_guard)
app.include_router(settings_router)
app.include_router(share_router)
app.include_router(share_public_router)
app.include_router(control_router)
app.include_router(team_workload_router)
app.include_router(backup_router)
app.include_router(case_report_router)
app.include_router(case_bundle_router)
app.include_router(case_campaign_router)
app.include_router(page_records_router)
app.include_router(library_advisories_router)
app.include_router(case_custody_router)
app.include_router(case_summary_router)
app.include_router(case_client_explanation_router)
app.include_router(case_quota_router)
app.include_router(release_gate_router)
app.include_router(case_company_router)
app.include_router(case_notices_router)
app.include_router(knowledge_graph_router)
app.include_router(playbook_runner_router)
app.include_router(command_centre_router)
app.include_router(directory_router)
app.include_router(evidence_retention_router)
app.include_router(seats_router)
app.include_router(subject_context_router)
app.include_router(case_throughput_router)
app.include_router(activity_statement_router)
app.include_router(designation_admin_router)
app.include_router(team_playbooks_router, dependencies=[module_guard("playbooks")])
app.include_router(case_playbooks_router, dependencies=[module_guard("playbooks")])
app.include_router(message_evidence_router)
app.include_router(media_evidence_router)
app.include_router(picture_text_router)
app.include_router(case_intake_router)
app.include_router(case_assistant_router)
app.include_router(provider_router)
app.include_router(site_public_router)
app.include_router(correction_public_router)
app.include_router(correction_admin_router)
app.include_router(status_public_router)
app.include_router(status_admin_router)
app.include_router(case_members_router)
app.include_router(capacity_limits_router)
app.include_router(submission_links_router)
app.include_router(submission_public_router)
app.include_router(api_sandbox_router)
app.include_router(case_clients_router)
app.include_router(client_cases_router)
app.include_router(uk_sanctions_router)
app.include_router(bitcoinheist_router)
app.include_router(graphsense_router)
app.include_router(ransomwhere_router)
app.include_router(case_hypotheses_router)
app.include_router(workspace_search_router)
app.include_router(case_tasks_router)
app.include_router(case_alert_rules_router)
app.include_router(case_deadlines_router)
app.include_router(case_time_router)
app.include_router(case_losses_router)
app.include_router(case_recoveries_router)
app.include_router(case_exhibits_router)
app.include_router(case_report_revisions_router)
app.include_router(case_preservation_router)
app.include_router(preservation_queue_router)
app.include_router(case_referral_docs_router)
app.include_router(case_authority_router)
app.include_router(case_counsel_router)
app.include_router(case_loss_verification_router)
app.include_router(case_scope_router)
app.include_router(case_client_intake_router)
app.include_router(case_triage_router)
app.include_router(case_receipts_router)
app.include_router(redaction_router)
app.include_router(report_quality_router)
app.include_router(investigator_home_router)
app.include_router(evidence_manifest_router)
app.include_router(interop_export_router)
app.include_router(graph_analytics_router)
app.include_router(evidence_graph_router)
app.include_router(case_exports_router)
app.include_router(sanctions_asof_router)
app.include_router(public_quality_router)
app.include_router(plans_router)
app.include_router(onboarding_router)
app.include_router(narrative_draft_router)
app.include_router(multi_review_router)
app.include_router(incident_router)
app.include_router(entity_links_router)
app.include_router(licence_register_router)
app.include_router(knowledge_router)
app.include_router(fusion_router)
app.include_router(risk_tiers_router)
app.include_router(policy_router)
app.include_router(sharing_router)
app.include_router(packs_router)
app.include_router(pursuit_router)
app.include_router(trace_cost_router)
app.include_router(rule_draft_router)
app.include_router(public_scam_lists_router)
app.include_router(support_router)
app.include_router(support_admin_router)
app.include_router(trace_templates_router)
app.include_router(risk_models_router)
app.include_router(score_drift_router)
app.include_router(risk_reviews_router)
app.include_router(risk_simulation_router)
app.include_router(risk_profiles_router)
app.include_router(entity_groups_router)
app.include_router(mbal_router)
app.include_router(db_intel_router)
app.include_router(central_admin_router)
app.include_router(central_shared_router)
app.include_router(copilot_router)
app.include_router(compare_wallets_router)
app.include_router(report_signing_router)
app.include_router(issued_reports_router)
app.include_router(report_compare_router)
app.include_router(report_signing_admin_router)
app.include_router(scam_admin_router)
app.include_router(evidence_router)
app.include_router(case_router)
app.include_router(auth_router)
app.include_router(api_tokens_router)
app.include_router(account_export_router, prefix=settings.API_PREFIX)
app.include_router(passkeys_router)
from app.signup import router as signup_router  # noqa: E402
app.include_router(signup_router)
app.include_router(audit_router)
app.include_router(client_export_audit_router)
app.include_router(development_progress_router)
app.include_router(release_register_router)
app.include_router(entitlements_router)
app.include_router(entitlements_admin_router)
app.include_router(features_router)


# Serve the first-party dashboard from the same origin as the API.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/dashboard", static_pages.PageFiles(directory=str(FRONTEND_DIR), html=True), name="dashboard")


@app.exception_handler(StarletteHTTPException)
async def not_found_page(request: Request, exc: StarletteHTTPException):
    """Browsers that open a missing page get a friendly 404 page; the API keeps its JSON errors."""
    page = FRONTEND_DIR / "404.html"
    if (exc.status_code == 404 and not request.url.path.startswith("/api/")
            and "text/html" in request.headers.get("accept", "") and page.is_file()):
        return static_pages.html(page, status_code=404)
    return await http_exception_handler(request, exc)


def _page(request: Request, name: str):
    return static_pages.html(FRONTEND_DIR / name, if_none_match=request.headers.get("if-none-match"))


@app.get("/", include_in_schema=False)
def root(request: Request):
    """Public website (master prompt section 6). Falls back to a short JSON note if the page is missing."""
    page = FRONTEND_DIR / "home.html"
    if page.is_file():
        return _page(request, "home.html")
    return {"project": settings.PROJECT_NAME, "version": settings.VERSION, "dashboard": "/dashboard/"}


@app.get("/solutions", include_in_schema=False)
@app.get("/about", include_in_schema=False)
@app.get("/trust", include_in_schema=False)
@app.get("/coverage", include_in_schema=False)
@app.get("/help", include_in_schema=False)
def site_page(request: Request):
    return _page(request, request.url.path.strip("/") + ".html")


@app.get("/legal", include_in_schema=False)
def legal_page(request: Request):
    return _page(request, "legal.html")


@app.get("/verify-report", include_in_schema=False)
def verify_report_page(request: Request):
    return _page(request, "verify-report.html")


@app.get("/guides", include_in_schema=False)
def guides_page(request: Request):
    return _page(request, "guides.html")


@app.get("/plans", include_in_schema=False)
def plans_page(request: Request):
    return _page(request, "plans.html")


@app.get("/sample-reports", include_in_schema=False)
def sample_reports_page(request: Request):
    return _page(request, "sample-reports.html")


@app.get("/demo", include_in_schema=False)
def demo_page(request: Request):
    return _page(request, "demo.html")


@app.get("/scam-patterns", include_in_schema=False)
def scam_patterns_page(request: Request):
    return _page(request, "scam-patterns.html")


@app.get("/recovery-scams", include_in_schema=False)
def recovery_scams_page(request: Request):
    return _page(request, "recovery-scams.html")


@app.get("/quality", include_in_schema=False)
def quality_page(request: Request):
    return _page(request, "quality.html")


@app.get("/developers", include_in_schema=False)
def developers_page(request: Request):
    return _page(request, "developers.html")


@app.get("/submit", include_in_schema=False)
def submit_page(request: Request):
    return _page(request, "submit.html")


@app.get("/status", include_in_schema=False)
def status_page(request: Request):
    return _page(request, "status.html")


@app.get("/correction", include_in_schema=False)
def correction_page(request: Request):
    return _page(request, "correction.html")


@app.get("/report", include_in_schema=False)
def report_page(request: Request):
    return _page(request, "report.html")


SOLUTION_PAGES = ("compliance", "vasps", "investigators", "institutions", "web3", "law-enforcement")


@app.get("/solutions/{name}", include_in_schema=False)
def solution_page(name: str, request: Request):
    if name not in SOLUTION_PAGES:
        raise StarletteHTTPException(status_code=404)
    return _page(request, f"solution-{name}.html")


PRODUCT_PAGES = ("trace", "explorer", "defi", "monitor", "risk", "cases", "ai", "osint")


@app.get("/products/suite", include_in_schema=False)
def utilities_page():
    """The utilities (decoder, approvals, contract inspection) are part of AMLPro Explorer; old links keep working."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/products/explorer", status_code=308)


@app.get("/kyt", include_in_schema=False)
def kyt_page():
    """KYT is part of AMLPro Risk & KYT; this short address leads there."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/products/risk", status_code=308)


@app.get("/products/{name}", include_in_schema=False)
def product_page(name: str, request: Request):
    if name not in PRODUCT_PAGES:
        raise StarletteHTTPException(status_code=404)
    return _page(request, "products.html")


@app.get("/privacy", include_in_schema=False)
@app.get("/terms", include_in_schema=False)
@app.get("/contact", include_in_schema=False)
def legal_shortcuts(request: Request):
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/legal#" + request.url.path.strip("/"), status_code=307)


@app.get("/api/v1/info")
def info():
    from app.db import database_path
    data_dir = database_path().parent
    # True when the data directory is its own mount (a Railway volume). False means the database lives in
    # the container's temporary filesystem and is lost on every redeploy.
    return {"project": settings.PROJECT_NAME, "version": settings.VERSION, "dashboard": "/dashboard/",
            "website": "/", "persistent_storage": os.path.ismount(data_dir)}


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": settings.PROJECT_NAME}


@app.get("/ready")
def readiness_check():
    ok, body = readiness()
    return JSONResponse(body, status_code=200 if ok else 503)
