# Databricks notebook source
# MAGIC %md
# MAGIC # Gold capability scoring — reproducible run + join to silver
# MAGIC
# MAGIC Builds a category-capability gold table from the silver facilities table using
# MAGIC `ai_query` (batched LLM inference), then joins the scores back to silver on
# MAGIC `unique_id`.
# MAGIC
# MAGIC **Steps**
# MAGIC 1. One LLM call scans the table to build a category *rubric* (key equipment / procedures / capabilities).
# MAGIC 2. Per-row LLM call → `summarized_capability` (list).
# MAGIC 3. Per-row LLM call → `scaled_capability` (float in [0, 1]).
# MAGIC 4. Join the gold scores to silver on `unique_id`.
# MAGIC
# MAGIC Use the widgets at the top. Set **`sample_rows = 0`** to score the full table
# MAGIC (≈20k LLM calls); leave it at `25` for a cheap test.

# COMMAND ----------

dbutils.widgets.text("category", "vaccination / immunization", "1. Category")
dbutils.widgets.text("silver_table", "dais_2026.silver.facilities", "2. Silver table")
dbutils.widgets.text("gold_table", "dais_2026.gold.vaccination_capability", "3. Gold table")
dbutils.widgets.text("model_endpoint", "databricks-meta-llama-3-3-70b-instruct", "4. Model endpoint")
dbutils.widgets.text("sample_rows", "25", "5. Sample rows (0 = all)")

category       = dbutils.widgets.get("category")
silver_table   = dbutils.widgets.get("silver_table")
gold_table     = dbutils.widgets.get("gold_table")
model_endpoint = dbutils.widgets.get("model_endpoint")
sample_rows    = int(dbutils.widgets.get("sample_rows") or "0")

cat_sql      = category.replace("'", "''")               # escape for SQL literal
gold_schema  = ".".join(gold_table.split(".")[:-1])      # catalog.schema
rubric_tmp   = f"{gold_schema}._rubric_tmp"
limit_clause = f"LIMIT {sample_rows}" if sample_rows > 0 else ""

print(f"category={category!r}  silver={silver_table}  gold={gold_table}")
print(f"endpoint={model_endpoint}  sample_rows={sample_rows or 'ALL'}")

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {gold_schema}")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Step 1 — scan the table, build the category rubric (one LLM call)

# COMMAND ----------

spark.sql(rf"""
CREATE OR REPLACE TABLE {rubric_tmp} AS
WITH corpus AS (
  SELECT substr(concat_ws('\n',
      array_join(collect_set(`procedure`), '\n'),
      array_join(collect_set(capability),  '\n'),
      array_join(collect_set(equipment),   '\n')
    ), 1, 30000) AS txt
  FROM {silver_table}
)
SELECT ai_query('{model_endpoint}',
  concat(
    'You are a clinical-capability analyst. From the text below, identify the items ',
    'that best indicate strong capability in the category "{cat_sql}". ',
    'Respond with ONLY a JSON object: ',
    '{{"key_equipment": [], "key_procedures": [], "key_capabilities": []}} ',
    'with at most 15 short items per list.\n\nTEXT:\n', txt),
  modelParameters => named_struct('temperature', 0.0)) AS rubric_json
FROM corpus
""")

display(spark.table(rubric_tmp))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Steps 2 & 3 — per-row summary + scaled score → gold table

# COMMAND ----------

spark.sql(rf"""
CREATE OR REPLACE TABLE {gold_table} AS
WITH sample AS (
  SELECT unique_id, name, facilityTypeId, latitude, longitude, pincode,
    concat_ws('\n',
      concat('Equipment: ',    coalesce(equipment,  '')),
      concat('Procedures: ',   coalesce(`procedure`,'')),
      concat('Capabilities: ', coalesce(capability, '')),
      concat('Specialties: ',  coalesce(specialties,''))) AS facility_text
  FROM {silver_table}
  {limit_clause}
),
scored AS (
  -- ONE LLM call per row (temperature 0) returns BOTH the MECE summary and the
  -- evidence-only score, so they stay mutually consistent.
  SELECT
    s.unique_id, s.name, s.facilityTypeId AS facility_type, s.latitude, s.longitude, s.pincode,
    from_json(regexp_extract(
      ai_query('{model_endpoint}',
        concat(
          'Category: "{cat_sql}". Reference indicators (JSON):\n', r.rubric_json,
          '\n\nAnalyze the FACILITY below for the category "{cat_sql}".\n\n',
          '1. summarized_capability: a MECE list of the distinct capabilities of this facility relevant to the category. ',
          'Mutually exclusive (no two items overlap or restate each other; merge synonyms and duplicates into one item) and ',
          'collectively exhaustive (include every distinct relevant capability that is stated; leave nothing relevant out). ',
          'Use ONLY what the facility text states; if none are stated, use []. ',
          '2. scaled_capability: a number from 0.0 to 1.0. Base it ONLY on stated evidence of the category; ',
          'if there is no such evidence, return 0.0. Do NOT infer from the general size, sophistication or unrelated services of the facility. ',
          'Guide: 0.0 none; 0.3 basic/incidental; 0.6 established service; 1.0 comprehensive specialised centre. ',
          'Respond with ONLY JSON: {{"summarized_capability": ["..."], "scaled_capability": 0.0}}.\n\nFACILITY:\n',
          s.facility_text),
        modelParameters => named_struct('temperature', 0.0)),
      '(?s)\\{{.*\\}}', 0),
      'STRUCT<summarized_capability: ARRAY<STRING>, scaled_capability: DOUBLE>') AS parsed
  FROM sample s CROSS JOIN {rubric_tmp} r
)
SELECT
  unique_id, name, facility_type, latitude, longitude, pincode,
  parsed.summarized_capability AS summarized_capability,
  least(1.0, greatest(0.0, parsed.scaled_capability)) AS scaled_capability
FROM scored
""")

spark.sql(f"DROP TABLE IF EXISTS {rubric_tmp}")
display(spark.table(gold_table))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Step 4 — join the gold scores back to silver on `unique_id`

# COMMAND ----------

from pyspark.sql import functions as F

gold   = spark.table(gold_table)
silver = spark.table(silver_table)

# Bring the gold scores onto every silver row (left join keeps all facilities;
# rows that weren't scored — e.g. when sample_rows < full table — get NULL scores).
enriched = (
    silver.alias("s")
    .join(
        gold.select(
            "unique_id",
            "summarized_capability",
            "scaled_capability",
        ).alias("g"),
        on="unique_id",
        how="left",
    )
)

# Persist the joined result for reuse.
enriched_table = f"{gold_table}_enriched"
(enriched.write.format("delta").mode("overwrite")
         .option("overwriteSchema", "true").saveAsTable(enriched_table))

print(f"Wrote {enriched_table}")
display(
    enriched.filter(F.col("scaled_capability").isNotNull())
            .orderBy(F.desc("scaled_capability"))
)

