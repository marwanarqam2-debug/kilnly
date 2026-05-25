"""Human-readable rendering of domain records for the CLI.

Rendering lives in thematic ``render_*`` modules; this facade
re-exports every renderer so handlers keep one import site.
"""

from .render_commerce import (  # noqa: F401
    catalogue_checklist_text as catalogue_checklist_text,
)
from .render_commerce import (
    catalogue_completeness_text as catalogue_completeness_text,
)
from .render_commerce import (
    catalogue_listing_line as catalogue_listing_line,
)
from .render_commerce import (
    catalogue_listing_text as catalogue_listing_text,
)
from .render_commerce import (
    catalogue_photo_line as catalogue_photo_line,
)
from .render_commerce import (
    catalogue_shoot_line as catalogue_shoot_line,
)
from .render_commerce import (
    catalogue_summary_text as catalogue_summary_text,
)
from .render_commerce import (
    consignment_line as consignment_line,
)
from .render_commerce import (
    cost_sheet_line as cost_sheet_line,
)
from .render_commerce import (
    cost_sheet_text as cost_sheet_text,
)
from .render_commerce import (
    costing_summary_text as costing_summary_text,
)
from .render_commerce import (
    credit_balance_text as credit_balance_text,
)
from .render_commerce import (
    credit_expiring_line as credit_expiring_line,
)
from .render_commerce import (
    credit_low_line as credit_low_line,
)
from .render_commerce import (
    credit_pack_line as credit_pack_line,
)
from .render_commerce import (
    credit_pack_text as credit_pack_text,
)
from .render_commerce import (
    credit_redeem_text as credit_redeem_text,
)
from .render_commerce import (
    credit_refund_text as credit_refund_text,
)
from .render_commerce import (
    credit_summary_text as credit_summary_text,
)
from .render_commerce import (
    entry_line as entry_line,
)
from .render_commerce import (
    exhibition_line as exhibition_line,
)
from .render_commerce import (
    exhibition_report_text as exhibition_report_text,
)
from .render_commerce import (
    expire_text as expire_text,
)
from .render_commerce import (
    gift_card_line as gift_card_line,
)
from .render_commerce import (
    gift_card_text as gift_card_text,
)
from .render_commerce import (
    layaway_due_line as layaway_due_line,
)
from .render_commerce import (
    layaway_overdue_line as layaway_overdue_line,
)
from .render_commerce import (
    layaway_plan_line as layaway_plan_line,
)
from .render_commerce import (
    layaway_plan_text as layaway_plan_text,
)
from .render_commerce import (
    layaway_summary_text as layaway_summary_text,
)
from .render_commerce import (
    liability_text as liability_text,
)
from .render_commerce import (
    margin_line as margin_line,
)
from .render_commerce import (
    payout_line as payout_line,
)
from .render_commerce import (
    redeem_line as redeem_line,
)
from .render_commerce import (
    repair_line as repair_line,
)
from .render_commerce import (
    repair_queue_line as repair_queue_line,
)
from .render_commerce import (
    repair_summary_text as repair_summary_text,
)
from .render_commerce import (
    repair_text as repair_text,
)
from .render_commerce import (
    repair_warranty_line as repair_warranty_line,
)
from .render_commerce import (
    return_liability_line as return_liability_line,
)
from .render_commerce import (
    return_line as return_line,
)
from .render_commerce import (
    return_reason_line as return_reason_line,
)
from .render_commerce import (
    return_text as return_text,
)
from .render_commerce import (
    returns_summary_text as returns_summary_text,
)
from .render_commerce import (
    rotation_line as rotation_line,
)
from .render_commerce import (
    sale_line as sale_line,
)
from .render_commerce import (
    sales_summary_text as sales_summary_text,
)
from .render_commerce import (
    shipment_claim_line as shipment_claim_line,
)
from .render_commerce import (
    shipment_line as shipment_line,
)
from .render_commerce import (
    shipment_text as shipment_text,
)
from .render_commerce import (
    shipment_transit_line as shipment_transit_line,
)
from .render_commerce import (
    shipping_summary_text as shipping_summary_text,
)
from .render_commerce import (
    tool_line as tool_line,
)
from .render_commerce import (
    tool_loan_line as tool_loan_line,
)
from .render_commerce import (
    tool_overdue_line as tool_overdue_line,
)
from .render_commerce import (
    tools_summary_text as tools_summary_text,
)
from .render_commerce import (
    underpriced_line as underpriced_line,
)
from .render_commerce import (
    venue_line as venue_line,
)
from .render_commerce import (
    warranty_outcome_line as warranty_outcome_line,
)
from .render_commerce import (
    waste_allocation_line as waste_allocation_line,
)
from .render_commerce import (
    waste_drum_line as waste_drum_line,
)
from .render_commerce import (
    waste_drum_text as waste_drum_text,
)
from .render_commerce import (
    waste_manifest_line as waste_manifest_line,
)
from .render_commerce import (
    waste_manifest_text as waste_manifest_text,
)
from .render_commerce import (
    waste_summary_text as waste_summary_text,
)
from .render_commerce import (
    wholesale_account_line as wholesale_account_line,
)
from .render_commerce import (
    wholesale_invoice_line as wholesale_invoice_line,
)
from .render_commerce import (
    wholesale_maker_line as wholesale_maker_line,
)
from .render_commerce import (
    wholesale_order_line as wholesale_order_line,
)
from .render_commerce import (
    wholesale_order_text as wholesale_order_text,
)
from .render_commerce import (
    wholesale_statement_text as wholesale_statement_text,
)
from .render_commerce import (
    wholesale_summary_text as wholesale_summary_text,
)
from .render_core import (  # noqa: F401
    _kg as _kg,
)
from .render_core import (
    _period_totals_text as _period_totals_text,
)
from .render_core import (
    aging_line as aging_line,
)
from .render_core import (
    audit_line as audit_line,
)
from .render_core import (
    cashflow_text as cashflow_text,
)
from .render_core import (
    clay_line as clay_line,
)
from .render_core import (
    data_result_line as data_result_line,
)
from .render_core import (
    digest_text as digest_text,
)
from .render_core import (
    doctor_text as doctor_text,
)
from .render_core import (
    invoice_line as invoice_line,
)
from .render_core import (
    invoice_text as invoice_text,
)
from .render_core import (
    listing as listing,
)
from .render_core import (
    member_line as member_line,
)
from .render_core import (
    member_statement_text as member_statement_text,
)
from .render_core import (
    period_line as period_line,
)
from .render_core import (
    period_report_text as period_report_text,
)
from .render_core import (
    period_text as period_text,
)
from .render_core import (
    retention_report_text as retention_report_text,
)
from .render_core import (
    tax_summary_text as tax_summary_text,
)
from .render_core import (
    valuation_text as valuation_text,
)
from .render_core import (
    verify_line as verify_line,
)
from .render_glazes import (  # noqa: F401
    analysis_line as analysis_line,
)
from .render_glazes import (
    analysis_text as analysis_text,
)
from .render_glazes import (
    approval_text as approval_text,
)
from .render_glazes import (
    ashwash_attention_line as ashwash_attention_line,
)
from .render_glazes import (
    ashwash_batch_line as ashwash_batch_line,
)
from .render_glazes import (
    ashwash_cycle_line as ashwash_cycle_line,
)
from .render_glazes import (
    ashwash_melt_line as ashwash_melt_line,
)
from .render_glazes import (
    ashwash_report_text as ashwash_report_text,
)
from .render_glazes import (
    ashwash_summary_text as ashwash_summary_text,
)
from .render_glazes import (
    batch_text as batch_text,
)
from .render_glazes import (
    bucket_attention_line as bucket_attention_line,
)
from .render_glazes import (
    bucket_forecast_line as bucket_forecast_line,
)
from .render_glazes import (
    bucket_line as bucket_line,
)
from .render_glazes import (
    bucket_summary_text as bucket_summary_text,
)
from .render_glazes import (
    bucket_text as bucket_text,
)
from .render_glazes import (
    chemical_line as chemical_line,
)
from .render_glazes import (
    chemistry_summary_text as chemistry_summary_text,
)
from .render_glazes import (
    cleaning_line as cleaning_line,
)
from .render_glazes import (
    cleaning_status_line as cleaning_status_line,
)
from .render_glazes import (
    clearance_text as clearance_text,
)
from .render_glazes import (
    colour_consistency_text as colour_consistency_text,
)
from .render_glazes import (
    colour_match_line as colour_match_line,
)
from .render_glazes import (
    colour_reading_line as colour_reading_line,
)
from .render_glazes import (
    colour_reading_text as colour_reading_text,
)
from .render_glazes import (
    colour_report_text as colour_report_text,
)
from .render_glazes import (
    colour_summary_text as colour_summary_text,
)
from .render_glazes import (
    colour_target_line as colour_target_line,
)
from .render_glazes import (
    colour_target_text as colour_target_text,
)
from .render_glazes import (
    compare_analyses_text as compare_analyses_text,
)
from .render_glazes import (
    decal_application_line as decal_application_line,
)
from .render_glazes import (
    decal_attention_line as decal_attention_line,
)
from .render_glazes import (
    decal_line as decal_line,
)
from .render_glazes import (
    decal_report_text as decal_report_text,
)
from .render_glazes import (
    decal_summary_text as decal_summary_text,
)
from .render_glazes import (
    decoration_history_text as decoration_history_text,
)
from .render_glazes import (
    decoration_session_line as decoration_session_line,
)
from .render_glazes import (
    decoration_session_text as decoration_session_text,
)
from .render_glazes import (
    decoration_step_text as decoration_step_text,
)
from .render_glazes import (
    decoration_summary_text as decoration_summary_text,
)
from .render_glazes import (
    decoration_workload_text as decoration_workload_text,
)
from .render_glazes import (
    defect_rate_line as defect_rate_line,
)
from .render_glazes import (
    defect_rates_text as defect_rates_text,
)
from .render_glazes import (
    dip_line as dip_line,
)
from .render_glazes import (
    glaze_batch_text as glaze_batch_text,
)
from .render_glazes import (
    glaze_line as glaze_line,
)
from .render_glazes import (
    glaze_text as glaze_text,
)
from .render_glazes import (
    kilnwash_application_line as kilnwash_application_line,
)
from .render_glazes import (
    kilnwash_attention_line as kilnwash_attention_line,
)
from .render_glazes import (
    kilnwash_batch_line as kilnwash_batch_line,
)
from .render_glazes import (
    kilnwash_inspection_line as kilnwash_inspection_line,
)
from .render_glazes import (
    kilnwash_report_text as kilnwash_report_text,
)
from .render_glazes import (
    kilnwash_summary_text as kilnwash_summary_text,
)
from .render_glazes import (
    oxide_profile_line as oxide_profile_line,
)
from .render_glazes import (
    oxide_profile_text as oxide_profile_text,
)
from .render_glazes import (
    sodafire_attention_line as sodafire_attention_line,
)
from .render_glazes import (
    sodafire_intro_line as sodafire_intro_line,
)
from .render_glazes import (
    sodafire_report_text as sodafire_report_text,
)
from .render_glazes import (
    sodafire_result_line as sodafire_result_line,
)
from .render_glazes import (
    sodafire_session_line as sodafire_session_line,
)
from .render_glazes import (
    sodafire_summary_text as sodafire_summary_text,
)
from .render_glazes import (
    spraybooth_attention_line as spraybooth_attention_line,
)
from .render_glazes import (
    spraybooth_booth_line as spraybooth_booth_line,
)
from .render_glazes import (
    spraybooth_report_text as spraybooth_report_text,
)
from .render_glazes import (
    spraybooth_session_line as spraybooth_session_line,
)
from .render_glazes import (
    spraybooth_summary_text as spraybooth_summary_text,
)
from .render_glazes import (
    terrasig_attention_line as terrasig_attention_line,
)
from .render_glazes import (
    terrasig_batch_line as terrasig_batch_line,
)
from .render_glazes import (
    terrasig_burnish_line as terrasig_burnish_line,
)
from .render_glazes import (
    terrasig_report_text as terrasig_report_text,
)
from .render_glazes import (
    terrasig_siphon_line as terrasig_siphon_line,
)
from .render_glazes import (
    terrasig_summary_text as terrasig_summary_text,
)
from .render_glazes import (
    tile_compare_text as tile_compare_text,
)
from .render_glazes import (
    tile_line as tile_line,
)
from .render_glazes import (
    untested_line as untested_line,
)
from .render_glazes import (
    verdict_text as verdict_text,
)
from .render_glazes import (
    what_if_text as what_if_text,
)
from .render_kilns import (  # noqa: F401
    _variance_text as _variance_text,
)
from .render_kilns import (
    _yield_group_text as _yield_group_text,
)
from .render_kilns import (
    atmosphere_report_text as atmosphere_report_text,
)
from .render_kilns import (
    burn_report_text as burn_report_text,
)
from .render_kilns import (
    calendar_line as calendar_line,
)
from .render_kilns import (
    calibration_line as calibration_line,
)
from .render_kilns import (
    calibration_summary_text as calibration_summary_text,
)
from .render_kilns import (
    cone_pack_line as cone_pack_line,
)
from .render_kilns import (
    corrected_reading_text as corrected_reading_text,
)
from .render_kilns import (
    cost_recovery_line as cost_recovery_line,
)
from .render_kilns import (
    curve_text as curve_text,
)
from .render_kilns import (
    drift_report_text as drift_report_text,
)
from .render_kilns import (
    element_balance_text as element_balance_text,
)
from .render_kilns import (
    element_summary_text as element_summary_text,
)
from .render_kilns import (
    element_zone_line as element_zone_line,
)
from .render_kilns import (
    element_zone_text as element_zone_text,
)
from .render_kilns import (
    energy_member_line as energy_member_line,
)
from .render_kilns import (
    energy_summary_text as energy_summary_text,
)
from .render_kilns import (
    energy_text as energy_text,
)
from .render_kilns import (
    energy_variance_line as energy_variance_line,
)
from .render_kilns import (
    external_line as external_line,
)
from .render_kilns import (
    external_overdue_line as external_overdue_line,
)
from .render_kilns import (
    external_queue_line as external_queue_line,
)
from .render_kilns import (
    external_summary_text as external_summary_text,
)
from .render_kilns import (
    external_text as external_text,
)
from .render_kilns import (
    firing_energy_line as firing_energy_line,
)
from .render_kilns import (
    firing_energy_text as firing_energy_text,
)
from .render_kilns import (
    firing_line as firing_line,
)
from .render_kilns import (
    firing_text as firing_text,
)
from .render_kilns import (
    fuel_event_line as fuel_event_line,
)
from .render_kilns import (
    fuel_reading_line as fuel_reading_line,
)
from .render_kilns import (
    fuel_summary_text as fuel_summary_text,
)
from .render_kilns import (
    furniture_line as furniture_line,
)
from .render_kilns import (
    furniture_summary_text as furniture_summary_text,
)
from .render_kilns import (
    furniture_use_line as furniture_use_line,
)
from .render_kilns import (
    kiln_line as kiln_line,
)
from .render_kilns import (
    kiln_stats_text as kiln_stats_text,
)
from .render_kilns import (
    lining_due_text as lining_due_text,
)
from .render_kilns import (
    lining_inspection_line as lining_inspection_line,
)
from .render_kilns import (
    load_line as load_line,
)
from .render_kilns import (
    load_plan_text as load_plan_text,
)
from .render_kilns import (
    load_text as load_text,
)
from .render_kilns import (
    meter_reading_line as meter_reading_line,
)
from .render_kilns import (
    packing_text as packing_text,
)
from .render_kilns import (
    pitfire_attention_line as pitfire_attention_line,
)
from .render_kilns import (
    pitfire_firing_line as pitfire_firing_line,
)
from .render_kilns import (
    pitfire_load_line as pitfire_load_line,
)
from .render_kilns import (
    pitfire_report_text as pitfire_report_text,
)
from .render_kilns import (
    pitfire_site_line as pitfire_site_line,
)
from .render_kilns import (
    pitfire_summary_text as pitfire_summary_text,
)
from .render_kilns import (
    plan_line as plan_line,
)
from .render_kilns import (
    queue_entry_line as queue_entry_line,
)
from .render_kilns import (
    queue_entry_text as queue_entry_text,
)
from .render_kilns import (
    queue_estimate_text as queue_estimate_text,
)
from .render_kilns import (
    queue_promote_text as queue_promote_text,
)
from .render_kilns import (
    queue_summary_text as queue_summary_text,
)
from .render_kilns import (
    queue_sweep_text as queue_sweep_text,
)
from .render_kilns import (
    raku_attention_line as raku_attention_line,
)
from .render_kilns import (
    raku_entry_line as raku_entry_line,
)
from .render_kilns import (
    raku_line as raku_line,
)
from .render_kilns import (
    raku_report_text as raku_report_text,
)
from .render_kilns import (
    raku_summary_text as raku_summary_text,
)
from .render_kilns import (
    reading_line as reading_line,
)
from .render_kilns import (
    relining_project_line as relining_project_line,
)
from .render_kilns import (
    relining_project_text as relining_project_text,
)
from .render_kilns import (
    relining_summary_text as relining_summary_text,
)
from .render_kilns import (
    saggar_attention_line as saggar_attention_line,
)
from .render_kilns import (
    saggar_expected_line as saggar_expected_line,
)
from .render_kilns import (
    saggar_firing_line as saggar_firing_line,
)
from .render_kilns import (
    saggar_line as saggar_line,
)
from .render_kilns import (
    saggar_report_text as saggar_report_text,
)
from .render_kilns import (
    saggar_summary_text as saggar_summary_text,
)
from .render_kilns import (
    schedule_line as schedule_line,
)
from .render_kilns import (
    schedule_text as schedule_text,
)
from .render_kilns import (
    sensor_due_line as sensor_due_line,
)
from .render_kilns import (
    sensor_line as sensor_line,
)
from .render_kilns import (
    service_due_line as service_due_line,
)
from .render_kilns import (
    stack_text as stack_text,
)
from .render_kilns import (
    stoke_event_line as stoke_event_line,
)
from .render_kilns import (
    stoking_summary_text as stoking_summary_text,
)
from .render_kilns import (
    tank_attention_line as tank_attention_line,
)
from .render_kilns import (
    tank_line as tank_line,
)
from .render_kilns import (
    uniformity_text as uniformity_text,
)
from .render_kilns import (
    watch_checkin_text as watch_checkin_text,
)
from .render_kilns import (
    watch_coverage_text as watch_coverage_text,
)
from .render_kilns import (
    watch_overdue_text as watch_overdue_text,
)
from .render_kilns import (
    watch_shift_line as watch_shift_line,
)
from .render_kilns import (
    watch_summary_text as watch_summary_text,
)
from .render_kilns import (
    yield_text as yield_text,
)
from .render_materials import (  # noqa: F401
    _lab_text as _lab_text,
)
from .render_materials import (
    ballmill_attention_line as ballmill_attention_line,
)
from .render_materials import (
    ballmill_mill_line as ballmill_mill_line,
)
from .render_materials import (
    ballmill_report_text as ballmill_report_text,
)
from .render_materials import (
    ballmill_run_line as ballmill_run_line,
)
from .render_materials import (
    ballmill_service_line as ballmill_service_line,
)
from .render_materials import (
    ballmill_summary_text as ballmill_summary_text,
)
from .render_materials import (
    blend_experiment_line as blend_experiment_line,
)
from .render_materials import (
    blend_experiment_text as blend_experiment_text,
)
from .render_materials import (
    blend_promoted_text as blend_promoted_text,
)
from .render_materials import (
    blend_report_text as blend_report_text,
)
from .render_materials import (
    blend_summary_text as blend_summary_text,
)
from .render_materials import (
    blend_text as blend_text,
)
from .render_materials import (
    blunger_attention_line as blunger_attention_line,
)
from .render_materials import (
    blunger_batch_line as blunger_batch_line,
)
from .render_materials import (
    blunger_expected_line as blunger_expected_line,
)
from .render_materials import (
    blunger_line as blunger_line,
)
from .render_materials import (
    blunger_report_text as blunger_report_text,
)
from .render_materials import (
    blunger_summary_text as blunger_summary_text,
)
from .render_materials import (
    bodyblend_batch_line as bodyblend_batch_line,
)
from .render_materials import (
    bodyblend_batch_text as bodyblend_batch_text,
)
from .render_materials import (
    bodyblend_compare_text as bodyblend_compare_text,
)
from .render_materials import (
    bodyblend_line as bodyblend_line,
)
from .render_materials import (
    bodyblend_plan_text as bodyblend_plan_text,
)
from .render_materials import (
    bodyblend_summary_text as bodyblend_summary_text,
)
from .render_materials import (
    bodyblend_text as bodyblend_text,
)
from .render_materials import (
    casting_summary_text as casting_summary_text,
)
from .render_materials import (
    claytrap_attention_line as claytrap_attention_line,
)
from .render_materials import (
    claytrap_expected_line as claytrap_expected_line,
)
from .render_materials import (
    claytrap_inspection_line as claytrap_inspection_line,
)
from .render_materials import (
    claytrap_line as claytrap_line,
)
from .render_materials import (
    claytrap_report_text as claytrap_report_text,
)
from .render_materials import (
    claytrap_summary_text as claytrap_summary_text,
)
from .render_materials import (
    contribution_line as contribution_line,
)
from .render_materials import (
    delivery_line as delivery_line,
)
from .render_materials import (
    delivery_text as delivery_text,
)
from .render_materials import (
    extruder_attention_line as extruder_attention_line,
)
from .render_materials import (
    extruder_die_line as extruder_die_line,
)
from .render_materials import (
    extruder_report_text as extruder_report_text,
)
from .render_materials import (
    extruder_run_line as extruder_run_line,
)
from .render_materials import (
    extruder_summary_text as extruder_summary_text,
)
from .render_materials import (
    filterpress_attention_line as filterpress_attention_line,
)
from .render_materials import (
    filterpress_cycle_line as filterpress_cycle_line,
)
from .render_materials import (
    filterpress_expected_line as filterpress_expected_line,
)
from .render_materials import (
    filterpress_press_line as filterpress_press_line,
)
from .render_materials import (
    filterpress_report_text as filterpress_report_text,
)
from .render_materials import (
    filterpress_summary_text as filterpress_summary_text,
)
from .render_materials import (
    grog_attention_line as grog_attention_line,
)
from .render_materials import (
    grog_expected_line as grog_expected_line,
)
from .render_materials import (
    grog_grading_line as grog_grading_line,
)
from .render_materials import (
    grog_issue_line as grog_issue_line,
)
from .render_materials import (
    grog_line as grog_line,
)
from .render_materials import (
    grog_report_text as grog_report_text,
)
from .render_materials import (
    grog_summary_text as grog_summary_text,
)
from .render_materials import (
    lab_batch_line as lab_batch_line,
)
from .render_materials import (
    lab_batch_text as lab_batch_text,
)
from .render_materials import (
    lab_flagged_line as lab_flagged_line,
)
from .render_materials import (
    lab_pending_line as lab_pending_line,
)
from .render_materials import (
    lab_summary_text as lab_summary_text,
)
from .render_materials import (
    lab_test_line as lab_test_line,
)
from .render_materials import (
    lab_test_text as lab_test_text,
)
from .render_materials import (
    lab_trend_text as lab_trend_text,
)
from .render_materials import (
    lot_line as lot_line,
)
from .render_materials import (
    material_line as material_line,
)
from .render_materials import (
    mold_line as mold_line,
)
from .render_materials import (
    movement_line as movement_line,
)
from .render_materials import (
    pour_line as pour_line,
)
from .render_materials import (
    pour_text as pour_text,
)
from .render_materials import (
    pugmill_attention_line as pugmill_attention_line,
)
from .render_materials import (
    pugmill_expected_line as pugmill_expected_line,
)
from .render_materials import (
    pugmill_mill_line as pugmill_mill_line,
)
from .render_materials import (
    pugmill_report_text as pugmill_report_text,
)
from .render_materials import (
    pugmill_run_line as pugmill_run_line,
)
from .render_materials import (
    pugmill_summary_text as pugmill_summary_text,
)
from .render_materials import (
    receiving_summary_text as receiving_summary_text,
)
from .render_materials import (
    reclaim_line as reclaim_line,
)
from .render_materials import (
    reclaim_summary_text as reclaim_summary_text,
)
from .render_materials import (
    reorder_line as reorder_line,
)
from .render_materials import (
    sieve_attention_line as sieve_attention_line,
)
from .render_materials import (
    sieve_expected_line as sieve_expected_line,
)
from .render_materials import (
    sieve_line as sieve_line,
)
from .render_materials import (
    sieve_report_text as sieve_report_text,
)
from .render_materials import (
    sieve_run_line as sieve_run_line,
)
from .render_materials import (
    sieve_summary_text as sieve_summary_text,
)
from .render_materials import (
    slabroller_attention_line as slabroller_attention_line,
)
from .render_materials import (
    slabroller_report_text as slabroller_report_text,
)
from .render_materials import (
    slabroller_roller_line as slabroller_roller_line,
)
from .render_materials import (
    slabroller_run_line as slabroller_run_line,
)
from .render_materials import (
    slabroller_service_line as slabroller_service_line,
)
from .render_materials import (
    slabroller_summary_text as slabroller_summary_text,
)
from .render_materials import (
    slip_line as slip_line,
)
from .render_materials import (
    stale_reclaim_line as stale_reclaim_line,
)
from .render_materials import (
    stock_summary_text as stock_summary_text,
)
from .render_materials import (
    stocktake_line as stocktake_line,
)
from .render_materials import (
    stocktake_text as stocktake_text,
)
from .render_materials import (
    wedging_attention_line as wedging_attention_line,
)
from .render_materials import (
    wedging_report_text as wedging_report_text,
)
from .render_materials import (
    wedging_session_line as wedging_session_line,
)
from .render_materials import (
    wedging_station_line as wedging_station_line,
)
from .render_materials import (
    wedging_summary_text as wedging_summary_text,
)
from .render_materials import (
    wildclay_attention_line as wildclay_attention_line,
)
from .render_materials import (
    wildclay_draw_line as wildclay_draw_line,
)
from .render_materials import (
    wildclay_history_text as wildclay_history_text,
)
from .render_materials import (
    wildclay_line as wildclay_line,
)
from .render_materials import (
    wildclay_report_text as wildclay_report_text,
)
from .render_materials import (
    wildclay_step_line as wildclay_step_line,
)
from .render_materials import (
    wildclay_summary_text as wildclay_summary_text,
)
from .render_materials import (
    wildclay_test_line as wildclay_test_line,
)
from .render_reports import (
    _fault_group_text as _fault_group_text,
)
from .render_reports import (
    fault_report_text as fault_report_text,
)
from .render_reports import (
    planner_capacity_text as planner_capacity_text,
)
from .render_studio import (  # noqa: F401
    access_summary_text as access_summary_text,
)
from .render_studio import (
    arrears_line as arrears_line,
)
from .render_studio import (
    availability_text as availability_text,
)
from .render_studio import (
    booking_line as booking_line,
)
from .render_studio import (
    cancellation_line as cancellation_line,
)
from .render_studio import (
    cert_check_text as cert_check_text,
)
from .render_studio import (
    cert_coverage_text as cert_coverage_text,
)
from .render_studio import (
    cert_expiring_line as cert_expiring_line,
)
from .render_studio import (
    cert_line as cert_line,
)
from .render_studio import (
    cert_summary_text as cert_summary_text,
)
from .render_studio import (
    cert_text as cert_text,
)
from .render_studio import (
    charge_line as charge_line,
)
from .render_studio import (
    claim_ageing_line as claim_ageing_line,
)
from .render_studio import (
    claim_line as claim_line,
)
from .render_studio import (
    claim_summary_text as claim_summary_text,
)
from .render_studio import (
    claim_text as claim_text,
)
from .render_studio import (
    classes_summary_text as classes_summary_text,
)
from .render_studio import (
    commission_line as commission_line,
)
from .render_studio import (
    commission_text as commission_text,
)
from .render_studio import (
    compliance_line as compliance_line,
)
from .render_studio import (
    course_fill_line as course_fill_line,
)
from .render_studio import (
    course_line as course_line,
)
from .render_studio import (
    course_revenue_line as course_revenue_line,
)
from .render_studio import (
    course_text as course_text,
)
from .render_studio import (
    denied_line as denied_line,
)
from .render_studio import (
    entitlements_text as entitlements_text,
)
from .render_studio import (
    expire_credit_text as expire_credit_text,
)
from .render_studio import (
    fob_line as fob_line,
)
from .render_studio import (
    fob_text as fob_text,
)
from .render_studio import (
    generate_text as generate_text,
)
from .render_studio import (
    instructor_session_line as instructor_session_line,
)
from .render_studio import (
    maintenance_summary_text as maintenance_summary_text,
)
from .render_studio import (
    member_shelf_text as member_shelf_text,
)
from .render_studio import (
    membership_line as membership_line,
)
from .render_studio import (
    membership_summary_text as membership_summary_text,
)
from .render_studio import (
    mentor_load_line as mentor_load_line,
)
from .render_studio import (
    mentorship_line as mentorship_line,
)
from .render_studio import (
    mentorship_progress_line as mentorship_progress_line,
)
from .render_studio import (
    mentorship_summary_text as mentorship_summary_text,
)
from .render_studio import (
    mentorship_text as mentorship_text,
)
from .render_studio import (
    occupancy_line as occupancy_line,
)
from .render_studio import (
    occupancy_text as occupancy_text,
)
from .render_studio import (
    overdue_review_line as overdue_review_line,
)
from .render_studio import (
    overdue_task_line as overdue_task_line,
)
from .render_studio import (
    party_line as party_line,
)
from .render_studio import (
    party_revenue_line as party_revenue_line,
)
from .render_studio import (
    party_summary_text as party_summary_text,
)
from .render_studio import (
    party_text as party_text,
)
from .render_studio import (
    pass_line as pass_line,
)
from .render_studio import (
    pipeline_text as pipeline_text,
)
from .render_studio import (
    rental_line as rental_line,
)
from .render_studio import (
    rental_text as rental_text,
)
from .render_studio import (
    residency_line as residency_line,
)
from .render_studio import (
    residency_occupancy_text as residency_occupancy_text,
)
from .render_studio import (
    residency_renewal_line as residency_renewal_line,
)
from .render_studio import (
    residency_summary_text as residency_summary_text,
)
from .render_studio import (
    residency_text as residency_text,
)
from .render_studio import (
    resource_line as resource_line,
)
from .render_studio import (
    safety_attention_text as safety_attention_text,
)
from .render_studio import (
    safety_line as safety_line,
)
from .render_studio import (
    safety_summary_text as safety_summary_text,
)
from .render_studio import (
    shelf_line as shelf_line,
)
from .render_studio import (
    shift_line as shift_line,
)
from .render_studio import (
    shift_text as shift_text,
)
from .render_studio import (
    statement_text as statement_text,
)
from .render_studio import (
    tap_text as tap_text,
)
from .render_studio import (
    task_line as task_line,
)
from .render_studio import (
    unclaimed_party_line as unclaimed_party_line,
)
from .render_studio import (
    unfilled_shift_line as unfilled_shift_line,
)
from .render_studio import (
    upcoming_party_line as upcoming_party_line,
)
from .render_studio import (
    volunteer_hours_line as volunteer_hours_line,
)
from .render_studio import (
    volunteer_line as volunteer_line,
)
from .render_studio import (
    volunteer_summary_text as volunteer_summary_text,
)
from .render_studio import (
    volunteer_text as volunteer_text,
)
from .render_studio import (
    waitlist_expire_text as waitlist_expire_text,
)
from .render_studio import (
    waitlist_line as waitlist_line,
)
from .render_studio import (
    waitlist_summary_text as waitlist_summary_text,
)
from .render_studio import (
    workload_text as workload_text,
)
from .render_ware import (  # noqa: F401
    abandoned_candidate_line as abandoned_candidate_line,
)
from .render_ware import (
    abandoned_case_line as abandoned_case_line,
)
from .render_ware import (
    abandoned_case_text as abandoned_case_text,
)
from .render_ware import (
    abandoned_summary_text as abandoned_summary_text,
)
from .render_ware import (
    assembly_job_line as assembly_job_line,
)
from .render_ware import (
    assembly_piece_text as assembly_piece_text,
)
from .render_ware import (
    assembly_report_text as assembly_report_text,
)
from .render_ware import (
    auction_line as auction_line,
)
from .render_ware import (
    auction_summary_text as auction_summary_text,
)
from .render_ware import (
    auction_text as auction_text,
)
from .render_ware import (
    bat_assignment_line as bat_assignment_line,
)
from .render_ware import (
    bat_attention_line as bat_attention_line,
)
from .render_ware import (
    bat_inspection_line as bat_inspection_line,
)
from .render_ware import (
    bat_line as bat_line,
)
from .render_ware import (
    bat_release_line as bat_release_line,
)
from .render_ware import (
    bat_report_text as bat_report_text,
)
from .render_ware import (
    bat_summary_text as bat_summary_text,
)
from .render_ware import (
    chucks_attention_line as chucks_attention_line,
)
from .render_ware import (
    chucks_chuck_line as chucks_chuck_line,
)
from .render_ware import (
    chucks_fit_line as chucks_fit_line,
)
from .render_ware import (
    chucks_report_text as chucks_report_text,
)
from .render_ware import (
    chucks_session_line as chucks_session_line,
)
from .render_ware import (
    chucks_summary_text as chucks_summary_text,
)
from .render_ware import (
    dampbox_care_text as dampbox_care_text,
)
from .render_ware import (
    dampbox_line as dampbox_line,
)
from .render_ware import (
    dampbox_overdue_text as dampbox_overdue_text,
)
from .render_ware import (
    dampbox_reading_text as dampbox_reading_text,
)
from .render_ware import (
    dampbox_removal_text as dampbox_removal_text,
)
from .render_ware import (
    dampbox_summary_text as dampbox_summary_text,
)
from .render_ware import (
    dampbox_text as dampbox_text,
)
from .render_ware import (
    drying_line as drying_line,
)
from .render_ware import (
    forms_attention_line as forms_attention_line,
)
from .render_ware import (
    forms_form_line as forms_form_line,
)
from .render_ware import (
    forms_report_text as forms_report_text,
)
from .render_ware import (
    forms_session_line as forms_session_line,
)
from .render_ware import (
    forms_size_line as forms_size_line,
)
from .render_ware import (
    forms_summary_text as forms_summary_text,
)
from .render_ware import (
    maker_provenance_line as maker_provenance_line,
)
from .render_ware import (
    overdue_loan_line as overdue_loan_line,
)
from .render_ware import (
    piece_event_line as piece_event_line,
)
from .render_ware import (
    piece_line as piece_line,
)
from .render_ware import (
    provenance_line as provenance_line,
)
from .render_ware import (
    provenance_summary_text as provenance_summary_text,
)
from .render_ware import (
    provenance_text as provenance_text,
)
from .render_ware import (
    quality_flaw_text as quality_flaw_text,
)
from .render_ware import (
    quality_line as quality_line,
)
from .render_ware import (
    quality_summary_text as quality_summary_text,
)
from .render_ware import (
    quality_text as quality_text,
)
from .render_ware import (
    series_measure_line as series_measure_line,
)
from .render_ware import (
    series_report_text as series_report_text,
)
from .render_ware import (
    series_run_line as series_run_line,
)
from .render_ware import (
    series_summary_text as series_summary_text,
)
from .render_ware import (
    set_line as set_line,
)
from .render_ware import (
    set_text as set_text,
)
from .render_ware import (
    sets_summary_text as sets_summary_text,
)
from .render_ware import (
    verify_text as verify_text,
)
