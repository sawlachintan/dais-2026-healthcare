# Databricks notebook source
# MAGIC %md
# MAGIC ## Gold layer — category capability scoring
# MAGIC
# MAGIC `generate_gold_table(category, target_location, silver_table_location)` builds a
# MAGIC category-specific gold table from the silver facilities table using LLM calls
# MAGIC (Databricks `ai_query`, which runs batched model inference across every row).

# COMMAND ----------

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import ArrayType, StringType, StructType, StructField, DoubleType

# Default chat endpoint. Override with any READY `llm/v1/chat` endpoint, e.g.
# "databricks-claude-opus-4-8" for higher quality or "databricks-gpt-oss-120b".
DEFAULT_MODEL_ENDPOINT = "databricks-meta-llama-3-3-70b-instruct"

# Robustly pull the JSON object out of an LLM response that may include prose.
_JSON_OBJECT = r"(?s)\{.*\}"


def generate_gold_table(
    category: str,
    target_location: str,
    silver_table_location: str,
    model_endpoint: str = DEFAULT_MODEL_ENDPOINT,
    sample_rows: int | None = None,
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
    # Scan the ENTIRE silver table and make ONE LLM call to identify the key
    # equipment, procedures and capabilities that characterise `category`.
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
    rubric = rubric[:6000]  # compact reference injected into every row prompt

    # --------------------------------------------------------- row-level setup
    # One compact text blob per facility describing what it offers.
    facilities = silver.withColumn(
        "facility_text",
        F.concat_ws(
            "\n",
            F.concat(F.lit("Equipment: "), F.coalesce(F.col("equipment"), F.lit(""))),
            F.concat(F.lit("Procedures: "), F.coalesce(F.col("procedure"), F.lit(""))),
            F.concat(F.lit("Capabilities: "), F.coalesce(F.col("capability"), F.lit(""))),
            F.concat(F.lit("Specialties: "), F.coalesce(F.col("specialties"), F.lit(""))),
        ),
    )

    # --------------------------------------------------------- Steps 2 & 3
    # ONE per-row LLM call (temperature 0 for reproducibility) returns BOTH
    # columns, so the score stays consistent with the summary:
    #   - summarized_capability: a MECE list (Mutually Exclusive, Collectively
    #     Exhaustive) of the facility's distinct capabilities in the category.
    #   - scaled_capability: a [0, 1] score grounded ONLY in stated evidence,
    #     so an empty summary yields a score near 0 (no inflation from a
    #     facility's general size or unrelated services).
    row_prompt = F.concat(
        F.lit(f'Category: "{category}". Reference indicators (JSON):\n'),
        F.lit(rubric),
        F.lit(
            f'\n\nAnalyze the FACILITY below for the category "{category}".\n\n'
            "1. summarized_capability: a MECE list of the distinct capabilities of this "
            f'facility relevant to "{category}".\n'
            "   - Mutually exclusive: no two items overlap or restate each other; merge "
            "synonyms and duplicates into a single item.\n"
            "   - Collectively exhaustive: include every distinct relevant capability that "
            "is stated; leave nothing relevant out.\n"
            "   - Use ONLY what the facility text states. If none are stated, use [].\n"
            f'2. scaled_capability: a number from 0.0 to 1.0 for capability in "{category}".\n'
            f"   - Base it ONLY on stated evidence of {category}. If there is no such "
            "evidence, return 0.0.\n"
            "   - Do NOT infer from the general size, sophistication or unrelated services "
            "of the facility.\n"
            "   - Guide: 0.0 none; 0.3 basic/incidental; 0.6 established service; "
            "1.0 comprehensive specialised centre.\n\n"
            "Respond with ONLY JSON: "
            '{"summarized_capability": ["..."], "scaled_capability": 0.0}.\n\nFACILITY:\n'
        ),
        F.col("facility_text"),
    )

    row_schema = StructType(
        [
            StructField("summarized_capability", ArrayType(StringType())),
            StructField("scaled_capability", DoubleType()),
        ]
    )

    gold = (
        facilities
        .withColumn("row_prompt", row_prompt)
        .withColumn(
            "llm_raw",
            F.expr(
                f"ai_query('{model_endpoint}', row_prompt, "
                "modelParameters => named_struct('temperature', 0.0))"
            ),
        )
        .withColumn("parsed", F.from_json(F.regexp_extract("llm_raw", _JSON_OBJECT, 0), row_schema))
        .withColumn("summarized_capability", F.col("parsed.summarized_capability"))
        .withColumn(
            "scaled_capability",
            F.least(F.lit(1.0), F.greatest(F.lit(0.0), F.col("parsed.scaled_capability"))),
        )
        .select(
            "unique_id",
            "name",
            F.col("facilityTypeId").alias("facility_type"),
            "latitude",
            "longitude",
            "pincode",  # passthrough from the silver (Medallion) facilities table
            "summarized_capability",
            "scaled_capability",
        )
    )

    (
        gold.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(target_location)
    )
    return spark.read.table(target_location)


# COMMAND ----------

# MAGIC %md
# MAGIC ### Example
# MAGIC Test on a small sample first (cheap), then run the full table.

# COMMAND ----------

# Cheap smoke test on 25 rows:
# gold = generate_gold_table(
#     category="oncology",
#     target_location="dais_2026.gold.oncology_capability",
#     silver_table_location="dais_2026.silver.facilities",
#     sample_rows=25,
# )
# gold.display()

# COMMAND ----------

# Full run (all rows):
# generate_gold_table(
#     category="oncology",
#     target_location="dais_2026.gold.oncology_capability",
#     silver_table_location="dais_2026.silver.facilities",
# )

