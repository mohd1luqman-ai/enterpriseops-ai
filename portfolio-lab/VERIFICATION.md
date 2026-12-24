# Local verification record

[Live portfolio](https://mohammed-luqman-ai-lab.proudcamel8193.chatgpt.site) · [Tested release](https://github.com/mohd1luqman-ai/enterpriseops-ai/commit/ea71c23582f6f7d3b34dee7da9454c8175ce094b)

On 24 December 2026 the clean Python release passed 71 checks. This is a local test record. It does not assert a successful GitHub Actions or Docker run.

| Suite | Passed | Evidence |
|---|---:|---|
| CareDesk | 32 | Created a new synthetic database, recovered 120 generated records and verified 120 audit events. |
| StrataChart | 34 | Confirmed aggregation parity on all 11 hourly buckets and checked that later price edits left earlier forecasts unchanged. |
| Search service | 5 | Checked readiness, lookup, rejection, query limits and metrics. |

## Where the models failed

The [32-case follow-up](CareDesk/data/router.json) contains 16 supported requests and 16 unrelated ones. Filtering improved correct rejections from 4 to 11 and reduced correct matches from 16 to 15. The word “lunch” caused a valid request about a radiology viewer to be rejected. The follow-up cases are synthetic and author-written.

Across [1,056 historical monthly forecast targets](StrataChart/data/monthly.json), the paired 95% uncertainty intervals for the difference between Ridge and EWMA all included zero. No consistent advantage is established.

## Reproduce

Use Python 3.12.16 from a clean checkout. From the repository root run

```sh
cd portfolio-lab
python -m pip install -r requirements.txt
python verify.py
```

The local environment reported a Starlette TestClient deprecation warning. The checks passed. Generated ticket and user records remain local.

## Passed checks


### CareDesk

- `test_01_pbkdf2_salted_hash_and_verify`
- `test_02_totp_mfa_rfc6238_valid_and_window`
- `test_03_jwt_hs256_valid_and_expiry`
- `test_04_jwt_rejects_alg_none_and_tampering`
- `test_05_fernet_field_encryption_roundtrip`
- `test_06_rbac_matrix_and_auditor_readonly`
- `test_07_bola_ownership_enforced`
- `test_08_sliding_window_rate_limiter`
- `test_09_phi_redaction_ssn_emirates_mrn_email_phone_ip`
- `test_10_phi_redaction_luhn_credit_card_and_api_key`
- `test_11_sla_p1_24x7_breach_and_escalation`
- `test_12_sla_p3_pause_window_prevents_false_breach`
- `test_13_sla_business_minutes_skip_weekend`
- `test_14_sla_warning_band_80pct`
- `test_15_hybrid_rag_citations_and_eval`
- `test_16_audit_hash_chain_detects_tampering`
- `test_17_backup_restore_drill_integrity_ok`
- `test_18_sqlite_wal_and_foreign_keys_enabled`
- `test_19_pydantic_extra_forbid_blocks_mass_assignment`
- `test_20_pydantic_login_totp_strict_6_digits`
- `test_21_response_model_excludes_secret_fields`
- `test_22_seeded_db_record_counts_and_integrity`
- `test_23_seeded_tickets_contain_no_raw_seed_phi`
- `test_24_empty_rag_query_safe`
- `test_25_escalation_ladder_monotonic`
- `test_26_password_dummy_verify_executes`
- `test_key_required`
- `test_owner`
- `test_runbooks`
- `test_calibrate`
- `test_coverage`
- `test_separation`

### StrataChart

- `test_future_does_not_change_forecast`
- `test_labels`
- `test_sample`
- `test_gap_and_future_perturbation`
- `test_missing_hour`
- `test_restart`
- `test_01_multi_symbol_isolation`
- `test_02_aggtrade_and_kline_domain_isolation`
- `test_03_duplicate_dropped`
- `test_04_gap_holds_watermark`
- `test_05_held_watermark_blocks_later_single_step_until_atomic_recovery`
- `test_06_atomic_bootstrap_handoff_success`
- `test_07_atomic_bootstrap_splice_gap_holds_watermark`
- `test_08_atomic_bootstrap_empty_snapshot_fails_safely`
- `test_09_atomic_bootstrap_internal_gap_rejected`
- `test_10_generation_guard_drops_stale_ws_frames`
- `test_11_invalid_aggtrade_rejected`
- `test_12_invalid_kline_ohlc_invariant_rejected`
- `test_13_rate_limit_dynamic_weights`
- `test_14_rate_limit_429_and_418_backoff`
- `test_15_rate_limit_safety_ceiling_enforced`
- `test_16_journal_roundtrip_and_crc_recovery`
- `test_17_inclusive_bar_count_formula`
- `test_18_ohlcv_aggregation_and_parity_exact`
- `test_19_ohlcv_parity_detects_drift`
- `test_20_ridge_ols_unpenalized_intercept`
- `test_21_ewma_forecast_is_causal`
- `test_22_qlike_minimum_at_truth`
- `test_23_block_bootstrap_ci_deterministic`
- `test_24_cohens_kappa_perfect_and_random`
- `test_25_fixed_regime_thresholds`
- `test_26_decimation_preserves_wicks`
- `test_27_xss_escape_helper`
- `test_28_percentile_summary_ordering`

### Search API

- `test_decline`
- `test_length`
- `test_metrics`
- `test_ready`
- `test_route`
