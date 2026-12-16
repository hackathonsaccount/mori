"""Shared type vocabulary.

Type constructors are deliberately explicit: a ``Table<LoadRow>`` is not the
same contract as a ``Table<FeatureRow>`` even though both are tables at runtime.
This is what lets the planner reason about semantic compatibility, not just
JSON shape.
"""

from __future__ import annotations

from .core import T, V

# --- generic ---------------------------------------------------------------
RAW_CSV = T("RawCSV", V("R"))
TABLE = T("Table", V("R"))
RAW_JSON = T("RawJSON", V("R"))

RAW_LOAD = T("RawCSV", T("LoadRow"))
RAW_TARIFF = T("RawCSV", T("TariffRow"))
RAW_BATTERY_SPEC = T("RawJSON", T("BatterySpecRaw"))
RAW_SITE_POLICY = T("RawJSON", T("SitePolicyRaw"))
TABLE_LOAD = T("Table", T("LoadRow"))
TABLE_TARIFF = T("Table", T("TariffRow"))
LOAD_PROFILE = T("LoadProfile")
TARIFF_SCHEDULE = T("TariffSchedule")
BATTERY_SPEC = T("BatterySpec")
SITE_POLICY = T("SitePolicy")
BATTERY = T("Battery")
CONTROL_PROBLEM_BATTERY = T("ControlProblem", BATTERY)
OBJECTIVE_LATTICE_BATTERY = T("ObjectiveLattice", BATTERY)
OPTIMAL_PATH_BATTERY = T("OptimalPath", BATTERY)
SCHEDULE_BATTERY = T("Schedule", BATTERY)
SIMULATION_BATTERY = T("SimulationResult", BATTERY)
SCHEDULE_CERT_BATTERY = T("ScheduleCertificate", BATTERY)

# --- features --------------------------------------------------------------
FEATURE = T("Churn")
RAW_FEATURES = T("RawCSV", T("FeatureRow"))
RAW_BUDGET_POLICY = T("RawJSON", T("BudgetPolicyRaw"))
TABLE_FEATURES = T("Table", T("FeatureRow"))
BUDGET_POLICY = T("BudgetPolicy")
FEATURE_CATALOG = T("FeatureCatalog")
SELECTION_PROBLEM = T("SelectionProblem", FEATURE)
SELECTION = T("Selection", FEATURE)
FEATURE_SET = T("FeatureSet", FEATURE)
SELECTION_CERT = T("SelectionCertificate", FEATURE)

# --- sensors ---------------------------------------------------------------
RAW_SENSOR = T("RawCSV", T("SensorRow"))
SENSOR_LOG = T("SensorLog")
ALIGNED_SENSOR = T("AlignedSensorLog")
DETRENDED_SENSOR = T("DetrendedSensorLog")
NORMALIZED_SENSOR = T("NormalizedSensorLog")
CORRELATION_SCAN = T("CorrelationScan")
COUPLING_EVIDENCE = T("CouplingEvidence")
SENSOR = T("Sensor")
COUPLING_DIAGNOSIS = T("CouplingDiagnosis", SENSOR)

# --- audit -----------------------------------------------------------------
PAYMENT = T("Payment")
RAW_LEDGER = T("RawCSV", T("LedgerRow"))
RAW_AUDIT_POLICY = T("RawJSON", T("AuditPolicyRaw"))
TABLE_LEDGER = T("Table", T("LedgerRow"))
AUDIT_POLICY = T("AuditPolicy")
NORMALIZED_LEDGER = T("NormalizedLedger")
PAYMENT_PAIRS = T("PaymentPairs")
SCORED_PAIRS = T("ScoredPaymentPairs")
PAYMENT_GRAPH = T("UndirectedGraph", PAYMENT)
PAYMENT_COMPONENTS = T("Components", PAYMENT)
AUDIT_REPORT = T("AuditReport", T("Payments"))

# --- surface-only / generic library vocabulary -----------------------------
HMM_OBS = T("HmmObservationSequence")
HMM_PARAMS = T("HmmParameters")
HMM_PATH = T("HmmStatePath")
CARGO_MANIFEST = T("CargoManifest")
CONTAINER_SPEC = T("ContainerSpec")
CARGO_PLAN = T("CargoPlan")
WEIGHTED_GRAPH = T("WeightedGraph", V("N"))
SHORTEST_PATH = T("ShortestPath", V("N"))
UNDIRECTED_GRAPH = T("UndirectedGraph", V("N"))
COMPONENTS = T("Components", V("N"))
VECTOR_TABLE = T("VectorTable")
CLUSTER_LABELING = T("ClusterLabeling")
NUMERIC_MATRIX = T("NumericMatrix")
PROJECTION_RESULT = T("ProjectionResult")
XY_TABLE = T("XYTable")
REGRESSION_MODEL = T("RegressionModel")
SAMPLE_VECTOR = T("SampleVector")
INTERVAL_ESTIMATE = T("IntervalEstimate")
NUMERIC_VECTOR = T("NumericVector")
HISTOGRAM = T("Histogram")
UNIFORM_SERIES = T("UniformSeries")
SPECTRUM = T("Spectrum")
CORRELATION_SUMMARY = T("CorrelationSummary")
RAW_TEXT = T("RawText")
NORMALIZED_TEXT = T("NormalizedText")
TEXT_PAIR = T("TextPair")
SIMILARITY_SCORE = T("SimilarityScore")
INTERVAL_SET = T("IntervalSet")
INTERVAL_PLAN = T("IntervalPlan")
SCORED_TABLE = T("ScoredTable")
