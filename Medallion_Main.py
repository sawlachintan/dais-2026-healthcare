# Databricks notebook source
# MAGIC %md
# MAGIC # Facilities medallion — Bronze → Silver → Gold
# MAGIC
# MAGIC Single pipeline for the facilities dataset:
# MAGIC - **Bronze**: raw copy from the Unity Catalog share.
# MAGIC - **Silver**: cleaned, de-corrupted, de-duplicated facilities (+ `pincode`).
# MAGIC - **Gold**: category capability scoring via `ai_query` (`generate_gold_table`).

# COMMAND ----------

# MAGIC %md
# MAGIC ## Bronze

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE dais_2026.bronze.facilities
# MAGIC AS
# MAGIC SELECT * FROM databricks_virtue_foundation_dataset_dais_2026.virtue_foundation_dataset.facilities

# COMMAND ----------

# MAGIC %md
# MAGIC ## Silver

# COMMAND ----------

# DBTITLE 1,Clean facilities data
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

# Load bronze facilities table
df_facilities = spark.table("dais_2026.bronze.facilities")

# Repair / quarantine column-shifted rows.
# Root cause: the source was ingested from CSV where rich-text / JSON fields
# (specialties, procedure, equipment, and a JSON-encoded `name`) contain embedded
# commas, double-quotes and newlines that were not properly escaped/quoted. That
# corrupted the field alignment in two ways:
#   (a) it shifted columns within some rows (e.g. coordinates landing in the
#       engagement_metrics_* columns), and
#   (b) it spilled fragments of records onto their own phantom rows (a stray
#       specialties array or a sentence of the description as a whole "row").
# Every genuine facility carries a UUID in `unique_id`; corrupted and phantom
# rows do not, so we use that as the integrity key. 10,000 rows are valid; 88
# are corruption artifacts and are dropped. The artifacts have no usable
# coordinates or identity, so they cannot be reliably un-shifted.
uuid_pattern = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

# Some valid rows store the facility name as a JSON object: {"name":"..."}.
# Recover the plain text name before it is carried into silver.
_name_is_json = F.col("name").rlike(r'^\s*\{\s*"name"')
df_facilities = df_facilities.withColumn(
    "name",
    F.when(_name_is_json, F.get_json_object(F.col("name"), "$.name")).otherwise(F.col("name")),
)

# Drop the corrupted / phantom rows that lack a valid UUID identity.
df_facilities = df_facilities.filter(F.col("unique_id").rlike(uuid_pattern))

# Clean the healthcare facilities dataset
columns_to_keep = ["unique_id", "name", "organization_type", "facilityTypeId", "latitude", "longitude", "numberDoctors", "capacity", "specialties", "procedure", "equipment", "capability", "address_zipOrPostcode"]
placeholder_pattern = r"(?i)^\s*(null|\*|\(\s*\))\s*$"


def clean_placeholder_strings(df):
    for field in df.schema.fields:
        if isinstance(field.dataType, StringType):
            trimmed = F.trim(F.col(field.name))
            df = df.withColumn(
                field.name,
                F.when(trimmed.rlike(placeholder_pattern), F.lit(None).cast("string")).otherwise(trimmed),
            )
    return df


silver_facilities = (
    clean_placeholder_strings(df_facilities.select(*columns_to_keep))
    # Latitude and longitude are already doubles, but ensure they're valid
    .withColumn("latitude",
                F.when((F.col("latitude").isNotNull()) &
                       (F.col("latitude").between(-90, 90)),
                       F.col("latitude"))
                 .otherwise(None))
    .withColumn("longitude",
                F.when((F.col("longitude").isNotNull()) &
                       (F.col("longitude").between(-180, 180)),
                       F.col("longitude"))
                 .otherwise(None))
    # Derive a clean 6-digit Indian pincode from the postal-code field.
    .withColumn("pincode", F.regexp_extract(F.col("address_zipOrPostcode"), r"([0-9]{6})", 1))
    .withColumn("pincode", F.when(F.col("pincode") == "", None).otherwise(F.col("pincode")))
    .drop("address_zipOrPostcode")
    .dropDuplicates()
)
silver_facilities.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("dais_2026.silver.facilities")
spark.table('dais_2026.silver.facilities').display()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Gold — category capability scoring
# MAGIC
# MAGIC `generate_gold_table(category, target_location, silver_table_location)` builds a
# MAGIC category-specific gold table from the silver facilities table using LLM calls
# MAGIC (Databricks `ai_query`, batched model inference across every row). One call per
# MAGIC row (temperature 0) returns a MECE `summarized_capability` list and an
# MAGIC evidence-only `scaled_capability` score in [0, 1].

# COMMAND ----------

import re
import json

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import ArrayType, StringType, StructType, StructField, DoubleType

# Default chat endpoint. Use a small/fast model for bulk scoring.
# Override with any READY `llm/v1/chat` endpoint, e.g. "databricks-meta-llama-3-3-70b-instruct"
# or "databricks-claude-opus-4-8" for higher quality, or "databricks-meta-llama-3-1-8b-instruct"
# for maximum speed.
DEFAULT_MODEL_ENDPOINT = "databricks-meta-llama-3-1-8b-instruct"

# Robustly pull the JSON object out of an LLM response that may include prose.
_JSON_OBJECT = r"(?s)\{.*\}"

# Words too generic to discriminate a category in the pre-filter.
_STOPWORDS = {
    "services", "service", "provides", "provide", "offers", "offer", "care",
    "hospital", "hospitals", "clinic", "clinics", "patient", "patients",
    "treatment", "treatments", "program", "programs", "programme", "center",
    "centre", "centers", "management", "general", "unit", "units", "facility",
    "facilities", "health", "healthcare", "medical", "with", "this", "that",
    "from", "items", "list", "including", "based", "using", "key",
    "equipment", "procedures", "capabilities", "procedure", "capability", "none",
}


def _category_filter_terms(category: str, rubric_text: str = "") -> list:
    """Last-resort category tokens for the cheap pre-filter."""
    terms = set()
    for w in re.findall(r"[a-z]{4,}", (category + " " + (rubric_text or "")).lower()):
        if w in _STOPWORDS:
            continue
        terms.add(w)
    return sorted(terms)


def _normalize_filter_terms(terms: list[str]) -> list:
    clean_terms = []
    for term in terms:
        term = re.sub(r"\s+", " ", str(term).strip().lower())
        if len(term) >= 4 and term not in _STOPWORDS:
            clean_terms.append(term)
    return sorted(set(clean_terms))


def _llm_filter_terms(spark, category: str, model_endpoint: str) -> list:
    """Generate high-signal candidate terms from the input category."""
    prompt = (
        "Generate high-signal keyword stems/phrases for finding healthcare facilities "
        f'relevant to this clinical category: "{category}".\n'
        "Return ONLY JSON: {\"filter_terms\": [\"...\"]}.\n"
        "Rules: at most 8 terms; prefer precise category-specific stems, procedures, "
        "equipment, or synonyms that should appear in facility text. Avoid generic "
        "healthcare words like hospital, clinic, care, service, treatment, medical, "
        "surgery, procedure, fertility, diagnostic, laboratory."
    )
    raw = (
        spark.range(1)
        .withColumn("prompt", F.lit(prompt))
        .withColumn(
            "terms_json",
            F.expr(
                f"ai_query('{model_endpoint}', prompt, "
                "modelParameters => named_struct('temperature', 0.0))"
            ),
        )
        .first()["terms_json"]
    ) or "{}"

    try:
        parsed = json.loads(re.search(_JSON_OBJECT, raw).group(0))
        return _normalize_filter_terms(parsed.get("filter_terms", []))
    except Exception:
        return []


def _fast_filter_terms(
    spark,
    category: str,
    model_endpoint: str,
    extra_filter_terms: list[str] | None = None,
) -> list:
    """Fast high-signal filter terms generated from the input category."""
    if extra_filter_terms:
        return _normalize_filter_terms(extra_filter_terms)

    return _llm_filter_terms(spark, category, model_endpoint) or _category_filter_terms(category, "")


def generate_gold_table(
    category: str,
    target_location: str,
    silver_table_location: str,
    model_endpoint: str = DEFAULT_MODEL_ENDPOINT,
    sample_rows: int | None = None,
    debug_counts: bool = False,
    facility_text_chars: int = 700,
    extra_filter_terms: list[str] | None = None,
):
    """Create a gold table scoring each facility's capability in ``category``.

    Args:
        category: clinical category to assess, e.g. "oncology", "cardiology".
        target_location: fully-qualified name of the gold table to create
            (``catalog.schema.table``).
        silver_table_location: fully-qualified name of the source silver table.
        model_endpoint: a Databricks ``llm/v1/chat`` serving endpoint.
        sample_rows: if set, only process this many rows (use for cheap testing
            before running the full ~10k-row table).
        debug_counts: if true, print candidate/non-candidate counts. Keep false
            for large runs to avoid extra Spark actions.
        facility_text_chars: max characters included in each per-row prompt.
        extra_filter_terms: optional high-signal category terms that must trigger
            candidate scoring. If omitted, terms are generated from ``category``.

    Output columns:
        unique_id, name, facility_type, latitude, longitude, pincode (all
        passthrough from silver), summarized_capability (array<string>),
        scaled_capability (double in [0, 1]).
    """
    spark = SparkSession.getActiveSession()
    silver = spark.read.table(silver_table_location)
    if sample_rows:
        silver = silver.limit(sample_rows)

    # ------------------------------------------------------------------ Step 1
    # Scan the selected silver rows and make one LLM call to identify key terms
    # for `category`.
    corpus = (
        silver.select(
            F.concat_ws(
                "\n",
                F.array_join(F.collect_set("equipment"), "\n"),
                F.array_join(F.collect_set("procedure"), "\n"),
                F.array_join(F.collect_set("capability"), "\n"),
            ).alias("corpus")
        ).first()["corpus"]
        or ""
    )
    corpus = corpus[:50000]  # keep the single prompt within the context window

    rubric_prompt = (
        "You are a clinical-capability analyst. Below is deduplicated free text describing "
        "equipment, procedures and capabilities across many healthcare facilities.\n"
        f'Identify the items that best indicate strong capability in the category "{category}".\n'
        'Respond with ONLY a JSON object: '
        '{"key_equipment": [...], "key_procedures": [...], "key_capabilities": [...]} '
        "with at most 15 short items per list.\n\nTEXT:\n" + corpus
    )

    rubric = (
        spark.range(1)
        .withColumn("prompt", F.lit(rubric_prompt))
        .withColumn(
            "rubric",
            F.expr(
                f"ai_query('{model_endpoint}', prompt, "
                "modelParameters => named_struct('temperature', 0.0))"
            ),
        )
        .first()["rubric"]
    ) or "{}"
    rubric = rubric[:700]  # compact reference injected into every row prompt

    # --------------------------------------------------------- row-level setup
    # One compact text blob per candidate facility. Capped to keep each LLM prompt
    # small; fewer input tokens is usually the main latency/cost lever.
    searchable_text = F.lower(
        F.concat_ws(
            " ",
            F.coalesce(F.col("equipment"), F.lit("")),
            F.coalesce(F.col("procedure"), F.lit("")),
            F.coalesce(F.col("capability"), F.lit("")),
            F.coalesce(F.col("specialties"), F.lit("")),
        )
    )

    facilities = silver.withColumn(
        "_searchable_text",
        searchable_text,
    )

    # --------------------------------------------------- Step 1b: pre-filter
    # Most facilities have nothing to do with the category. Build a cheap keyword
    # filter from the category + rubric terms and LLM-score ONLY the candidates;
    # every other row gets an empty summary and a 0.0 score with NO model call.
    # Prefer fast high-signal terms. Avoid using rubric terms in the filter by
    # default; they can be noisy and increase LLM calls.
    filter_terms = _fast_filter_terms(spark, category, model_endpoint, extra_filter_terms)
    if filter_terms:
        filter_regex = "(" + "|".join(re.escape(t) for t in filter_terms) + ")"
        facilities = facilities.withColumn(
            "_is_candidate", F.col("_searchable_text").rlike(filter_regex)
        )
    else:  # no usable terms -> fall back to scoring everything
        facilities = facilities.withColumn("_is_candidate", F.lit(True))

    if debug_counts:
        _n_total = facilities.count()
        _n_cand = facilities.filter(F.col("_is_candidate")).count()
        print(f"Pre-filter: {_n_cand}/{_n_total} rows -> LLM; "
              f"{_n_total - _n_cand} auto-scored 0.0.")

    out_cols = [
        "unique_id",
        "name",
        F.col("facilityTypeId").alias("facility_type"),
        "latitude",
        "longitude",
        "pincode",
        "summarized_capability",
        "scaled_capability",
    ]

    # --------------------------------------------------------- Steps 2 & 3
    # ONE per-distinct-prompt LLM call (temperature 0 for reproducibility)
    # returns BOTH columns, so the score stays consistent with the summary:
    #   - summarized_capability: a MECE list (Mutually Exclusive, Collectively
    #     Exhaustive) of the facility's distinct capabilities in the category.
    #   - scaled_capability: a [0, 1] score grounded ONLY in stated evidence,
    #     so an empty summary yields a score near 0 (no inflation from a
    #     facility's general size or unrelated services).
    candidate_facilities = (
        facilities.filter(F.col("_is_candidate"))
        .withColumn(
            "facility_text",
            F.substring(
                F.concat_ws(
                    "\n",
                    F.concat(F.lit("Equipment: "), F.coalesce(F.col("equipment"), F.lit(""))),
                    F.concat(F.lit("Procedures: "), F.coalesce(F.col("procedure"), F.lit(""))),
                    F.concat(F.lit("Capabilities: "), F.coalesce(F.col("capability"), F.lit(""))),
                    F.concat(F.lit("Specialties: "), F.coalesce(F.col("specialties"), F.lit(""))),
                ),
                1,
                facility_text_chars,
            ),
        )
        .withColumn("_facility_text_hash", F.sha2(F.col("facility_text"), 256))
        .drop("_searchable_text", "_is_candidate")
    )

    row_prompt = F.concat(
        F.lit(f'Category: "{category}". Indicators JSON:\n'),
        F.lit(rubric),
        F.lit(
            "\n\nFirst decide whether the facility text contains direct stated evidence for "
            f'the category "{category}". Evidence for other clinical categories is irrelevant. '
            "If the text describes unrelated capabilities, return is_relevant=false, "
            "summarized_capability=[], and all scores 0.0. "
            "Only when is_relevant=true, summarize category-specific capabilities as a MECE "
            "list and score four evidence dimensions from 0.00 "
            "to 1.00 using two decimal places: relevance_score, breadth_score, "
            "specificity_score, comprehensiveness_score. Do not use buckets; use small "
            "differences when evidence differs. Relevance means how directly the text matches "
            "the category. Breadth means number/diversity of distinct relevant capabilities. "
            "Specificity means concrete equipment/procedures/services instead of vague claims. "
            "Comprehensiveness means whether the text indicates a complete specialized service. "
            "The summarized_capability list must contain only capabilities directly relevant "
            "to the requested category; never include unrelated services. Make the list MECE: "
            "merge synonyms, near-duplicates, and parent/child paraphrases into one canonical "
            "short noun phrase. Prefer labels like \"Vaccination\" over \"Offers vaccination "
            "services\". Do not include both a broad label and a narrower restatement unless "
            "the narrower item is a distinct capability with separate evidence. "
            "Respond only as JSON: "
            '{"is_relevant": false, "summarized_capability": ["..."], "relevance_score": 0.0, '
            '"breadth_score": 0.0, "specificity_score": 0.0, '
            '"comprehensiveness_score": 0.0}.\n\nFACILITY:\n'
        ),
        F.col("facility_text"),
    )

    row_schema = StructType(
        [
            StructField("is_relevant", StringType()),
            StructField("summarized_capability", ArrayType(StringType())),
            StructField("relevance_score", DoubleType()),
            StructField("breadth_score", DoubleType()),
            StructField("specificity_score", DoubleType()),
            StructField("comprehensiveness_score", DoubleType()),
        ]
    )

    # Candidates: one ai_query call per distinct facility text, not per row.
    scored_text = (
        candidate_facilities.select("_facility_text_hash", "facility_text")
        .dropDuplicates(["_facility_text_hash"])
        .withColumn("row_prompt", row_prompt)
        .withColumn(
            "llm_raw",
            F.expr(
                f"ai_query('{model_endpoint}', row_prompt, "
                "modelParameters => named_struct('temperature', 0.0))"
            ),
        )
        .withColumn("parsed", F.from_json(F.regexp_extract("llm_raw", _JSON_OBJECT, 0), row_schema))
        .withColumn("_is_relevant_llm", F.lower(F.col("parsed.is_relevant")).isin("true", "1", "yes"))
        .withColumn(
            "_canonical_capabilities",
            F.expr(
                """
                array_distinct(
                  transform(
                    filter(coalesce(parsed.summarized_capability, array()), x -> x is not null and trim(x) != ''),
                    x -> initcap(
                      regexp_replace(
                        regexp_replace(
                          regexp_replace(
                            regexp_replace(lower(trim(x)), '^(offers?|provides?|available|has)\\\\s+', ''),
                            '\\\\s+(services?|service|capabilities|capability|facility|facilities)$',
                            ''
                          ),
                          '\\\\s+',
                          ' '
                        ),
                        '^(.+?)\\\\s+(for|in)\\\\s+.+$',
                        '$1'
                      )
                    )
                  )
                )
                """
            ),
        )
        .withColumn(
            "summarized_capability",
            F.when(
                F.col("_is_relevant_llm"),
                F.col("_canonical_capabilities"),
            ).otherwise(F.array().cast("array<string>")),
        )
        .withColumn(
            "scaled_capability",
            F.when(
                F.col("_is_relevant_llm"),
                F.round(
                    F.least(
                        F.lit(1.0),
                        F.greatest(
                            F.lit(0.0),
                            F.coalesce(F.col("parsed.relevance_score"), F.lit(0.0)) * F.lit(0.40)
                            + F.coalesce(F.col("parsed.breadth_score"), F.lit(0.0)) * F.lit(0.20)
                            + F.coalesce(F.col("parsed.specificity_score"), F.lit(0.0)) * F.lit(0.25)
                            + F.coalesce(F.col("parsed.comprehensiveness_score"), F.lit(0.0)) * F.lit(0.15),
                        ),
                    ),
                    3,
                ),
            ).otherwise(F.lit(0.0)),
        )
        .select("_facility_text_hash", "summarized_capability", "scaled_capability")
    )

    scored = (
        candidate_facilities
        .join(scored_text, "_facility_text_hash", "left")
        .select(*out_cols)
    )

    # Non-candidates: no model call -- deterministic empty summary / 0.0 score.
    non_candidates = (
        facilities.filter(~F.col("_is_candidate"))
        .withColumn("summarized_capability", F.array().cast("array<string>"))
        .withColumn("scaled_capability", F.lit(0.0))
        .select(*out_cols)
    )

    gold = scored.unionByName(non_candidates)

    (
        gold.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(target_location)
    )
    return spark.read.table(target_location)


# COMMAND ----------

gold_vaccination = generate_gold_table(
    category="child health and vaccination",
    target_location="dais_2026.gold.vaccination_capability",
    silver_table_location="dais_2026.silver.facilities",
    sample_rows=None,
)

gold_vaccination.orderBy(F.desc("scaled_capability")).display()

# COMMAND ----------

gold_maternal = generate_gold_table(
    category="maternal and reproductive health",
    target_location="dais_2026.gold.maternal_capability",
    silver_table_location="dais_2026.silver.facilities",
    sample_rows=None,
)

# COMMAND ----------

gold_household = generate_gold_table(
    category="household conditions (electricity, water, sanitation, clean fuel, health insurance)",
    target_location="dais_2026.gold.household_capability",
    silver_table_location="dais_2026.silver.facilities",
    sample_rows=None,
)

# COMMAND ----------

gold_nutrition = generate_gold_table(
    category="nutrition",
    target_location="dais_2026.gold.nutrition_capability",
    silver_table_location="dais_2026.silver.facilities",
    sample_rows=None,
)
