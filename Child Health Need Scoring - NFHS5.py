# Databricks notebook source
# DBTITLE 1,1️⃣ Introduction & Overview
# MAGIC %md
# MAGIC # 🏥 Child Health Need Level Scoring - NFHS-5
# MAGIC
# MAGIC ## Overview
# MAGIC District-level child health need scoring using India's NFHS-5 (2019-21) data:
# MAGIC * **Calculate Need Scores (0-100)** - higher = greater need
# MAGIC * **Assess Confidence** - sample size + data completeness
# MAGIC * **Prioritize Districts** - for healthcare resource allocation
# MAGIC
# MAGIC **Dataset**: `dais_2026.bronze.nfhs_5_district_health_indicators`
# MAGIC
# MAGIC ## Sections
# MAGIC 1. Introduction *(you are here)*
# MAGIC 2. Data Exploration
# MAGIC 3. Indicator Selection (4 domains)
# MAGIC 4. Normalization
# MAGIC 5. Composite Scoring
# MAGIC 6. Confidence & Categorization
# MAGIC 7. Visualizations
# MAGIC 8. Insights & Recommendations
# MAGIC 9. Optional: Save Results
# MAGIC
# MAGIC **Run cells 2-8 sequentially** to generate the complete analysis.

# COMMAND ----------

# DBTITLE 1,2️⃣ Data Exploration
# MAGIC %md
# MAGIC ---
# MAGIC # 2️⃣ Data Exploration

# COMMAND ----------

# DBTITLE 1,Load Sample + Check Completeness
# MAGIC %sql
# MAGIC -- View sample data and check data quality
# MAGIC SELECT 
# MAGIC   'Total Districts' as metric,
# MAGIC   CAST(COUNT(*) AS STRING) as value
# MAGIC FROM dais_2026.bronze.nfhs_5_district_health_indicators
# MAGIC UNION ALL
# MAGIC SELECT 'Total States', CAST(COUNT(DISTINCT state_ut) AS STRING)
# MAGIC FROM dais_2026.bronze.nfhs_5_district_health_indicators
# MAGIC UNION ALL
# MAGIC SELECT 'Stunting Completeness %', 
# MAGIC   CAST(ROUND(COUNT(child_u5_who_are_stunted_height_for_age_18_pct) * 100.0 / COUNT(*), 1) AS STRING)
# MAGIC FROM dais_2026.bronze.nfhs_5_district_health_indicators
# MAGIC UNION ALL
# MAGIC SELECT 'Vaccination Completeness %',
# MAGIC   CAST(ROUND(COUNT(child_12_23m_fully_vaccinated_based_on_information_from_eit_pct) * 100.0 / COUNT(*), 1) AS STRING)
# MAGIC FROM dais_2026.bronze.nfhs_5_district_health_indicators

# COMMAND ----------

# DBTITLE 1,3️⃣ Indicator Selection: 4 Domains
# MAGIC %md
# MAGIC ---
# MAGIC # 3️⃣ Indicator Selection
# MAGIC
# MAGIC ## 4 Key Domains
# MAGIC **A. Nutrition & Growth** (higher % = worse): Stunting, wasting, underweight, anemia  
# MAGIC **B. Immunization** (lower % = worse): Full vaccination, BCG, polio  
# MAGIC **C. Infant Feeding** (lower % = worse): Breastfeeding, adequate diet  
# MAGIC **D. Illness** (higher % = worse): Diarrhea, ARI

# COMMAND ----------

# DBTITLE 1,4️⃣ Normalization
# MAGIC %md
# MAGIC ---
# MAGIC # 4️⃣ Normalization
# MAGIC
# MAGIC **Problem**: Indicators have opposite meanings
# MAGIC **Solution**: Invert "good when high" indicators → All scores where **higher = greater need**

# COMMAND ----------

# DBTITLE 1,Create Normalized View
# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW normalized_child_health AS
# MAGIC SELECT 
# MAGIC   district_name, state_ut, households_surveyed, women_15_49_interviewed,
# MAGIC   -- Nutrition (keep as-is: higher = worse)
# MAGIC   TRY_CAST(REGEXP_REPLACE(TRIM(child_u5_who_are_stunted_height_for_age_18_pct), '[^0-9.]', '') AS DOUBLE) AS stunting_score,
# MAGIC   TRY_CAST(REGEXP_REPLACE(TRIM(child_u5_who_are_wasted_weight_for_height_18_pct), '[^0-9.]', '') AS DOUBLE) AS wasting_score,
# MAGIC   TRY_CAST(REGEXP_REPLACE(TRIM(child_u5_who_are_underweight_weight_for_age_18_pct), '[^0-9.]', '') AS DOUBLE) AS underweight_score,
# MAGIC   TRY_CAST(REGEXP_REPLACE(TRIM(child_6_59m_who_are_anaemic_lt_11_0_g_dl_22_pct), '[^0-9.]', '') AS DOUBLE) AS anemia_score,
# MAGIC   -- Immunization (INVERT: higher gap = worse)
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(child_12_23m_fully_vaccinated_based_on_information_from_eit_pct), '[^0-9.]', '') AS DOUBLE) AS vaccination_gap_score,
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(child_12_23m_who_have_received_bcg_pct), '[^0-9.]', '') AS DOUBLE) AS bcg_gap_score,
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(child_12_23m_who_have_received_3_doses_of_polio_vaccine_pct), '[^0-9.]', '') AS DOUBLE) AS polio_gap_score,
# MAGIC   -- Feeding (INVERT: higher gap = worse)
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(child_u6m_exclusively_breastfed_pct), '[^0-9.]', '') AS DOUBLE) AS breastfeeding_gap_score,
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(children_under_age_3_years_breastfed_within_one_hour_of_bir_pct), '[^0-9.]', '') AS DOUBLE) AS early_bf_gap_score,
# MAGIC   100 - TRY_CAST(REGEXP_REPLACE(TRIM(total_child_6_23m_receiving_an_adequate_diet16_17_pct), '[^0-9.]', '') AS DOUBLE) AS adequate_diet_gap_score,
# MAGIC   -- Illness (keep as-is: higher = worse)
# MAGIC   prev_diarrhoea_2wk_child_u5_pct AS diarrhea_score,
# MAGIC   children_prev_symptoms_of_acute_respiratory_infection_ari_2_pct AS ari_score
# MAGIC FROM dais_2026.bronze.nfhs_5_district_health_indicators;
# MAGIC
# MAGIC SELECT 'Normalized view created' AS status, COUNT(*) as districts FROM normalized_child_health

# COMMAND ----------

# DBTITLE 1,5️⃣ Composite Need Scoring
# MAGIC %md
# MAGIC ---
# MAGIC # 5️⃣ Composite Need Scoring
# MAGIC
# MAGIC **Priority-Weighted Formula**:  
# MAGIC Nutrition 35% | Immunization 30% | Feeding 25% | Illness 10%

# COMMAND ----------

# DBTITLE 1,Calculate Need Scores
# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW child_health_need_scores AS
# MAGIC SELECT 
# MAGIC   district_name, state_ut, households_surveyed, women_15_49_interviewed,
# MAGIC   -- Priority-weighted score
# MAGIC   ROUND(
# MAGIC     (COALESCE(stunting_score, 0) * 0.15) + (COALESCE(wasting_score, 0) * 0.10) + 
# MAGIC     (COALESCE(underweight_score, 0) * 0.05) + (COALESCE(anemia_score, 0) * 0.05) +
# MAGIC     (COALESCE(vaccination_gap_score, 0) * 0.20) + (COALESCE(bcg_gap_score, 0) * 0.05) + 
# MAGIC     (COALESCE(polio_gap_score, 0) * 0.05) + (COALESCE(breastfeeding_gap_score, 0) * 0.10) + 
# MAGIC     (COALESCE(early_bf_gap_score, 0) * 0.08) + (COALESCE(adequate_diet_gap_score, 0) * 0.07) +
# MAGIC     (COALESCE(diarrhea_score, 0) * 0.06) + (COALESCE(ari_score, 0) * 0.04), 2
# MAGIC   ) AS priority_weighted_need_score,
# MAGIC   -- Domain breakdowns
# MAGIC   ROUND((COALESCE(stunting_score, 0) + COALESCE(wasting_score, 0) + 
# MAGIC          COALESCE(underweight_score, 0) + COALESCE(anemia_score, 0)) / 4.0, 2) AS nutrition_domain_score,
# MAGIC   ROUND((COALESCE(vaccination_gap_score, 0) + COALESCE(bcg_gap_score, 0) + 
# MAGIC          COALESCE(polio_gap_score, 0)) / 3.0, 2) AS immunization_domain_score,
# MAGIC   ROUND((COALESCE(breastfeeding_gap_score, 0) + COALESCE(early_bf_gap_score, 0) + 
# MAGIC          COALESCE(adequate_diet_gap_score, 0)) / 3.0, 2) AS feeding_domain_score,
# MAGIC   ROUND((COALESCE(diarrhea_score, 0) + COALESCE(ari_score, 0)) / 2.0, 2) AS illness_domain_score
# MAGIC FROM normalized_child_health;
# MAGIC
# MAGIC SELECT 'Need scores calculated' AS status, COUNT(*) as districts FROM child_health_need_scores

# COMMAND ----------

# DBTITLE 1,6️⃣ Confidence & Final Categorization
# MAGIC %md
# MAGIC ---
# MAGIC # 6️⃣ Confidence & Categorization
# MAGIC
# MAGIC **Confidence** = (Sample Size × 0.6) + (Completeness × 0.4)  
# MAGIC **Need Levels**: Critical (60-100) | High (40-59) | Moderate (20-39) | Low (0-19)

# COMMAND ----------

# DBTITLE 1,Calculate Confidence + Categorize
# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW final_child_health_scores AS
# MAGIC WITH confidence_calc AS (
# MAGIC   SELECT s.*, n.stunting_score, n.wasting_score, n.underweight_score, n.anemia_score,
# MAGIC     n.vaccination_gap_score, n.breastfeeding_gap_score, n.early_bf_gap_score, 
# MAGIC     n.adequate_diet_gap_score, n.diarrhea_score, n.ari_score,
# MAGIC     -- Confidence score
# MAGIC     ROUND((LEAST(s.households_surveyed / 1000.0, 1.0) * 0.6 + 
# MAGIC       (CASE WHEN n.stunting_score IS NOT NULL THEN 1 ELSE 0 END +
# MAGIC        CASE WHEN n.wasting_score IS NOT NULL THEN 1 ELSE 0 END +
# MAGIC        CASE WHEN n.vaccination_gap_score IS NOT NULL THEN 1 ELSE 0 END +
# MAGIC        CASE WHEN n.breastfeeding_gap_score IS NOT NULL THEN 1 ELSE 0 END +
# MAGIC        CASE WHEN n.diarrhea_score IS NOT NULL THEN 1 ELSE 0 END) / 5.0 * 0.4) * 100, 1
# MAGIC     ) AS confidence_score
# MAGIC   FROM child_health_need_scores s
# MAGIC   JOIN normalized_child_health n ON s.district_name = n.district_name AND s.state_ut = n.state_ut
# MAGIC )
# MAGIC SELECT 
# MAGIC   district_name, state_ut, priority_weighted_need_score AS child_health_need_score,
# MAGIC   CASE 
# MAGIC     WHEN priority_weighted_need_score >= 60 THEN 'Critical'
# MAGIC     WHEN priority_weighted_need_score >= 40 THEN 'High'
# MAGIC     WHEN priority_weighted_need_score >= 20 THEN 'Moderate'
# MAGIC     ELSE 'Low'
# MAGIC   END AS need_level,
# MAGIC   confidence_score,
# MAGIC   CASE WHEN confidence_score >= 70 THEN 'High' WHEN confidence_score >= 40 THEN 'Medium' ELSE 'Low' END AS confidence_level,
# MAGIC   nutrition_domain_score, immunization_domain_score, feeding_domain_score, illness_domain_score,
# MAGIC   households_surveyed, women_15_49_interviewed
# MAGIC FROM confidence_calc
# MAGIC ORDER BY child_health_need_score DESC;
# MAGIC
# MAGIC SELECT 'Final scoring complete!' AS status

# COMMAND ----------

# DBTITLE 1,Summary by Need Level
# MAGIC %sql
# MAGIC SELECT need_level, COUNT(*) as districts,
# MAGIC   ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER(), 1) as pct,
# MAGIC   ROUND(AVG(child_health_need_score), 1) as avg_score,
# MAGIC   SUM(CASE WHEN confidence_level = 'High' THEN 1 ELSE 0 END) as high_confidence
# MAGIC FROM final_child_health_scores
# MAGIC GROUP BY need_level
# MAGIC ORDER BY CASE need_level WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Moderate' THEN 3 ELSE 4 END

# COMMAND ----------

# DBTITLE 1,7️⃣ Visualizations
# MAGIC %md
# MAGIC ---
# MAGIC # 7️⃣ Visualizations

# COMMAND ----------

# DBTITLE 1,Create 4-Panel Visualization Dashboard
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

sns.set_style("whitegrid")
df = spark.table("final_child_health_scores").toPandas()
print(f"📊 Loaded {len(df)} districts")

fig = plt.figure(figsize=(16, 12))

# 1. Distribution
ax1 = plt.subplot(2, 2, 1)
ax1.hist(df['child_health_need_score'], bins=30, color='steelblue', alpha=0.7, edgecolor='black')
ax1.axvline(df['child_health_need_score'].mean(), color='red', linestyle='--', linewidth=2, 
            label=f'Mean: {df["child_health_need_score"].mean():.1f}')
ax1.axvline(60, color='darkred', linestyle=':', alpha=0.6, label='Critical (60)')
ax1.axvline(40, color='orange', linestyle=':', alpha=0.6, label='High (40)')
ax1.set_xlabel('Need Score', fontweight='bold')
ax1.set_ylabel('District Count', fontweight='bold')
ax1.set_title('Distribution of Need Scores', fontsize=13, fontweight='bold')
ax1.legend()
ax1.grid(axis='y', alpha=0.3)

# 2. Top States
ax2 = plt.subplot(2, 2, 2)
state_avg = df.groupby('state_ut')['child_health_need_score'].mean().nlargest(12)
colors = plt.cm.RdYlGn_r(np.linspace(0.3, 0.9, len(state_avg)))
ax2.barh(range(len(state_avg)), state_avg.values, color=colors, edgecolor='black')
ax2.set_yticks(range(len(state_avg)))
ax2.set_yticklabels(state_avg.index, fontsize=9)
ax2.set_xlabel('Avg Need Score', fontweight='bold')
ax2.set_title('Top 12 States by Need', fontsize=13, fontweight='bold')
ax2.axvline(60, color='darkred', linestyle='--', alpha=0.4)
ax2.grid(axis='x', alpha=0.3)

# 3. Need vs Confidence
ax3 = plt.subplot(2, 2, 3)
colors_map = {'Critical': 'darkred', 'High': 'orange', 'Moderate': 'gold', 'Low': 'green'}
for level in ['Low', 'Moderate', 'High', 'Critical']:
    subset = df[df['need_level'] == level]
    ax3.scatter(subset['child_health_need_score'], subset['confidence_score'], 
                c=colors_map[level], label=level, alpha=0.6, s=40, edgecolors='black', linewidth=0.5)
need_med, conf_med = df['child_health_need_score'].median(), df['confidence_score'].median()
ax3.axvline(need_med, color='gray', linestyle='--', alpha=0.5)
ax3.axhline(conf_med, color='gray', linestyle='--', alpha=0.5)
ax3.text(need_med+12, conf_med+8, 'High Priority\nQuadrant', fontsize=9, ha='center',
         bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.3))
ax3.set_xlabel('Need Score', fontweight='bold')
ax3.set_ylabel('Confidence Score', fontweight='bold')
ax3.set_title('Priority Quadrants', fontsize=13, fontweight='bold')
ax3.legend(title='Need Level', fontsize=8, loc='lower left')
ax3.grid(alpha=0.3)

# 4. Need Level Pie
ax4 = plt.subplot(2, 2, 4)
need_counts = df['need_level'].value_counts().reindex(['Critical', 'High', 'Moderate', 'Low']).fillna(0)
colors_pie = ['darkred', 'orange', 'gold', 'green']
wedges, texts, autotexts = ax4.pie(need_counts.values, labels=need_counts.index, colors=colors_pie, 
                                     autopct='%1.1f%%', startangle=90, 
                                     wedgeprops={'edgecolor': 'black', 'linewidth': 1.5})
for autotext in autotexts:
    autotext.set_color('white')
    autotext.set_fontweight('bold')
ax4.set_title(f'Districts by Need Level (N={len(df)})', fontsize=13, fontweight='bold')

plt.tight_layout()
plt.show()

print(f"🎯 High Priority: {len(df[(df['child_health_need_score'] >= need_med) & (df['confidence_score'] >= conf_med)])} districts")

# COMMAND ----------

# DBTITLE 1,8️⃣ Insights & Recommendations
# MAGIC %md
# MAGIC ---
# MAGIC # 8️⃣ Insights & Recommendations

# COMMAND ----------

display(spark.table("final_child_health_scores"))

# COMMAND ----------

# DBTITLE 1,Top 10 Priority Districts
# MAGIC %sql
# MAGIC -- High need + High confidence = Priority interventions
# MAGIC SELECT district_name, state_ut, child_health_need_score, need_level, confidence_level,
# MAGIC   nutrition_domain_score, immunization_domain_score, feeding_domain_score, illness_domain_score
# MAGIC FROM final_child_health_scores
# MAGIC WHERE confidence_level = 'High'
# MAGIC ORDER BY child_health_need_score DESC
# MAGIC LIMIT 10

# COMMAND ----------

# DBTITLE 1,💾 OPTIONAL: Save to Silver Layer
# MAGIC %sql
# MAGIC CREATE TABLE dais_2026.silver.child_health_need_scores AS
# MAGIC SELECT 
# MAGIC   district_name,
# MAGIC   state_ut,
# MAGIC   child_health_need_score,
# MAGIC   need_level,
# MAGIC   confidence_score,
# MAGIC   confidence_level,
# MAGIC   nutrition_domain_score,
# MAGIC   immunization_domain_score,
# MAGIC   feeding_domain_score,
# MAGIC   illness_domain_score,
# MAGIC   households_surveyed,
# MAGIC   women_15_49_interviewed,
# MAGIC   CURRENT_TIMESTAMP() as scored_at,
# MAGIC   'NFHS-5 (2019-21)' as data_source,
# MAGIC   'priority_weighted' as scoring_method
# MAGIC FROM final_child_health_scores;
# MAGIC

# COMMAND ----------

# DBTITLE 1,States Needing Coordinated Programs
# MAGIC %sql
# MAGIC SELECT state_ut, COUNT(*) as total_districts,
# MAGIC   SUM(CASE WHEN need_level = 'Critical' THEN 1 ELSE 0 END) as critical,
# MAGIC   SUM(CASE WHEN need_level IN ('Critical','High') THEN 1 ELSE 0 END) as critical_plus_high,
# MAGIC   ROUND(AVG(child_health_need_score), 1) as avg_score
# MAGIC FROM final_child_health_scores
# MAGIC GROUP BY state_ut HAVING COUNT(*) >= 3
# MAGIC ORDER BY critical DESC, avg_score DESC
# MAGIC LIMIT 12

# COMMAND ----------

# DBTITLE 1,Domain Analysis
# MAGIC %sql
# MAGIC SELECT 'Nutrition' as domain, ROUND(AVG(nutrition_domain_score),1) as avg_score,
# MAGIC   COUNT(CASE WHEN nutrition_domain_score>=50 THEN 1 END) as high_need_districts
# MAGIC FROM final_child_health_scores
# MAGIC UNION ALL SELECT 'Immunization', ROUND(AVG(immunization_domain_score),1),
# MAGIC   COUNT(CASE WHEN immunization_domain_score>=50 THEN 1 END) FROM final_child_health_scores
# MAGIC UNION ALL SELECT 'Feeding', ROUND(AVG(feeding_domain_score),1),
# MAGIC   COUNT(CASE WHEN feeding_domain_score>=50 THEN 1 END) FROM final_child_health_scores
# MAGIC UNION ALL SELECT 'Illness', ROUND(AVG(illness_domain_score),1),
# MAGIC   COUNT(CASE WHEN illness_domain_score>=50 THEN 1 END) FROM final_child_health_scores
# MAGIC ORDER BY avg_score DESC

# COMMAND ----------

# DBTITLE 1,Key Recommendations
# MAGIC %md
# MAGIC ## 🎯 Key Recommendations
# MAGIC
# MAGIC ### 1. Immediate Interventions
# MAGIC Deploy resources to top 10 priority districts:
# MAGIC * Mobile health units
# MAGIC * Nutrition supplementation (ICDS)
# MAGIC * Catch-up vaccination campaigns
# MAGIC * Breastfeeding counseling
# MAGIC
# MAGIC ### 2. State-Level Coordination
# MAGIC States with multiple critical districts need coordinated programs:
# MAGIC * District health task forces
# MAGIC * Share best practices
# MAGIC * Request NHM funds
# MAGIC
# MAGIC ### 3. Domain-Specific Strategies
# MAGIC **Nutrition**: Therapeutic feeding, anemia screening  
# MAGIC **Immunization**: Catch-up campaigns, logistics  
# MAGIC **Feeding**: Breastfeeding support, education
# MAGIC
# MAGIC ### 4. Monitor Progress
# MAGIC * Quarterly reviews
# MAGIC * Target: 20% reduction in Critical districts within 2 years

# COMMAND ----------

# DBTITLE 1,9️⃣ OPTIONAL: Save Results
# MAGIC %sql
# MAGIC -- Uncomment to save (creates new table, will fail if table already exists)
# MAGIC
# MAGIC CREATE TABLE dais_2026.bronze.district_child_health_need_scores AS
# MAGIC SELECT district_name, state_ut, child_health_need_score, need_level,
# MAGIC   confidence_score, confidence_level,
# MAGIC   nutrition_domain_score, immunization_domain_score, feeding_domain_score, illness_domain_score,
# MAGIC   households_surveyed, women_15_49_interviewed,
# MAGIC   CURRENT_TIMESTAMP() as scored_at, 'NFHS-5 (2019-21)' as source
# MAGIC FROM final_child_health_scores;

# COMMAND ----------


